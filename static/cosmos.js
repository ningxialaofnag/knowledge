import { select as X } from "d3-selection";
import "d3-transition";
import { easeCircleInOut as Et, easeCircleOut as Ot, easeCircleIn as Vt, easeExpInOut as Wt, easeExpOut as Gt, easeExpIn as Ht, easeSinInOut as qt, easeSinOut as Xt, easeSinIn as jt, easeCubicInOut as Zt, easeCubicOut as Yt, easeCubicIn as Kt, easeQuadInOut as Re, easeQuadOut as Tt, easeQuadIn as Dt, easeLinear as zt } from "d3-ease";
import { zoomIdentity as ye, zoom as wt, ZoomTransform as Qe } from "d3-zoom";
import { color as $t } from "d3-color";
import Qt from "dompurify";
import { scaleLinear as Je, scalePow as Jt } from "d3-scale";
import { mat3 as re, vec3 as y, mat4 as Q } from "gl-matrix";
import { Random as ei } from "random";
import ti from "gl-bench";
import { Buffer as P, textureFormatDecoder as ii, UniformStore as z, Texture as S, luma as ni } from "@luma.gl/core";
import { Model as D } from "@luma.gl/engine";
import { range as si } from "d3-array";
import { drag as oi } from "d3-drag";
import { WebGLStateTracker as ri, webgl2Adapter as ai } from "@luma.gl/webgl";
class Ee {
  constructor() {
    this._mask = new Uint8Array(0), this._size = 0;
  }
  /** How many indices are marked. */
  get size() {
    return this._size;
  }
  /** Whether `index` is in the list. */
  has(e) {
    return e >= 0 && e < this._mask.length && this._mask[e] === 1;
  }
  /**
   * Replace the contents. `rowCount` bounds the mask; indices outside it are ignored, matching
   * how the status-texture builders already guard against out-of-range indices.
   */
  set(e, t) {
    this._mask.length < t ? this._mask = new Uint8Array(t) : this._mask.fill(0, 0, t);
    let i = 0;
    for (let n = 0; n < e.length; n++) {
      const s = e[n];
      s >= 0 && s < t && this._mask[s] === 0 && (this._mask[s] = 1, i += 1);
    }
    this._size = i;
  }
  /** Drop all marks, keeping the buffer for reuse. */
  clear() {
    this._mask.fill(0), this._size = 0;
  }
}
const he = 1e-3, Fe = 64, li = 1, di = 1e3, Ft = 8, hi = 4, Ce = 2;
class ci {
  constructor() {
    this.pointsTextureSize = 0, this.linksTextureSize = 0, this.alpha = 1, this.transform = re.create(), this.screenSize = [0, 0], this.mousePosition = [0, 0], this.mousePosition3D = [0, 0, 0], this.dragPlanePoint3D = void 0, this.screenMousePosition = [0, 0], this.searchArea = [[0, 0], [0, 0]], this.isSimulationRunning = !1, this.simulationProgress = 0, this.maxPointSize = Fe, this.hoveredPoint = void 0, this.focusedPoint = void 0, this.draggingPointIndex = void 0, this.hoveredLinkIndex = void 0, this.adjustedSpaceSize = E.spaceSize, this.spaceDimensions = 2, this.viewProjection3D = void 0, this.depthFadeRange = [0, 1], this.isSpaceKeyPressed = !1, this.webglMaxTextureSize = 16384, this.hoveredPointRingColor = [1, 1, 1, yi], this.focusedPointRingColor = [1, 1, 1, ki], this.outlinedPointRingColor = [1, 1, 1, 1], this.outlinedPointRingShade = 2, this.pointDefaultStrokeShade = 0, this.pointDefaultStrokeRgba = void 0, this.highlightedPointSet = void 0, this.outlinedPointSet = void 0, this.hoveredLinkColor = [-1, -1, -1, -1], this.greyoutPointColor = [-1, -1, -1, -1], this.isDarkenGreyout = !1, this.isLinkHoveringEnabled = !1, this.alphaTarget = 0, this.scalePointX = Je(), this.scalePointY = Je(), this.random = new ei(), this._backgroundColor = [0, 0, 0, 0], this.alphaDecay = (e) => 1 - Math.pow(he, 1 / e);
  }
  get backgroundColor() {
    return this._backgroundColor;
  }
  get is3D() {
    return this.spaceDimensions === 3;
  }
  /**
   * Gets the transformation matrix as a 4x4 matrix for std140 uniform buffer layout.
   *
   * This method converts the internal 3x3 transformation matrix (mat3) to a 4x4 matrix format
   * required by WebGPU uniform buffers using the std140 layout standard.
   *
   * ## Matrix Storage Format
   *
   * Matrices are stored in **column-major order** (GLSL convention). The internal `transform`
   * array is a 9-element array representing a 3x3 matrix:
   *
   * ```
   * [m00, m10, m20, m01, m11, m21, m02, m12, m22]
   * ```
   *
   * Which represents the matrix:
   * ```
   * [m00 m01 m02]
   * [m10 m11 m12]
   * [m20 m21 m22]
   * ```
   *
   * ## Why This Conversion Is Needed
   *
   * The internal `transform` property stores a 3x3 matrix (9 elements) which is sufficient for
   * 2D transformations (translation, rotation, scaling in x/y plane). However, when passing
   * transformation matrices to GPU shaders via uniform buffers, we must comply with the std140
   * layout standard.
   *
   * ### std140 Layout Requirements
   *
   * The std140 layout standard (used in both OpenGL and WebGPU) defines strict alignment rules:
   *
   * 1. **Matrix Alignment**: In std140, matrices are stored as arrays of column vectors
   *    - `mat3` requires each column to be aligned to 16 bytes (vec4 alignment)
   *    - This means `mat3` occupies 3 columns × 16 bytes = 48 bytes total
   *    - `mat4` occupies 4 columns × 16 bytes = 64 bytes total
   *
   * 2. **Alignment Issues with mat3**:
   *    - The 48-byte size of `mat3` creates awkward alignment and padding requirements
   *    - Different GPU drivers may handle `mat3` padding inconsistently
   *    - This can lead to data misalignment and incorrect transformations
   *
   * 3. **Why mat4 is Preferred**:
   *    - `mat4` has clean 64-byte alignment (power of 2)
   *    - Consistent behavior across all GPU drivers and platforms
   *    - The shader can easily extract the 3x3 portion: `mat3 transformMat3 = mat3(transformationMatrix)`
   *    - The 4th column is set to `[0, 0, 0, 1]` (homogeneous coordinate) which doesn't affect 2D transforms
   *
   * ### Conversion Process
   *
   * The 3x3 matrix is converted to 4x4 by:
   * - Placing the 3x3 values in the top-left corner (preserving column-major order)
   * - Setting the 4th column to `[0, 0, 0, 1]` (homogeneous coordinate)
   * - The 4th row is implicitly `[0, 0, 0, 1]` due to column-major storage
   *
   * This creates a valid 4x4 transformation matrix that:
   * - Maintains the same 2D transformation behavior
   * - Satisfies std140 alignment requirements
   * - Works consistently across all GPU platforms
   *
   * ### Usage in Shaders
   *
   * Shaders using uniform buffers receive this as `mat4` and extract the 3x3 portion:
   * ```glsl
   * layout(std140) uniform uniforms {
   *   mat4 transformationMatrix;
   * } uniforms;
   *
   * mat3 transformMat3 = mat3(uniforms.transformationMatrix);
   * vec3 final = transformMat3 * vec3(position, 1);
   * ```
   *
   * @returns A 16-element array representing a 4x4 matrix in column-major order,
   *          suitable for std140 uniform buffer layout. The matrix preserves the
   *          2D transformation from the original 3x3 matrix.
   *
   * @example
   * ```typescript
   * const matrix = store.transformationMatrix4x4;
   * uniformStore.setUniforms({
   *   uniforms: {
   *     transformationMatrix: matrix  // Expects mat4x4<f32> in shader
   *   }
   * });
   * ```
   */
  get transformationMatrix4x4() {
    if (this.is3D && this.viewProjection3D) return this.viewProjection3D;
    const e = this.transform;
    if (e.length !== 9)
      throw new Error(`Transform must be a 9-element array (3x3 matrix), got ${e.length} elements`);
    return [
      e[0],
      e[1],
      e[2],
      0,
      // Column 0
      e[3],
      e[4],
      e[5],
      0,
      // Column 1
      e[6],
      e[7],
      e[8],
      0,
      // Column 2
      0,
      0,
      0,
      1
      // Column 3 (homogeneous)
    ];
  }
  set backgroundColor(e) {
    this._backgroundColor = e;
    const t = mi(e[0], e[1], e[2]);
    if (this.div) {
      const i = t > 0.65 ? "black" : "white";
      this.div.style.setProperty("--cosmosgl-attribution-color", i), this.div.style.setProperty("--cosmosgl-error-message-color", i), this.div.style.backgroundColor = `rgba(${e[0] * 255}, ${e[1] * 255}, ${e[2] * 255}, ${e[3]})`;
    }
    this.isDarkenGreyout = t < 0.65;
  }
  addRandomSeed(e) {
    this.random = this.random.clone(e);
  }
  getRandomFloat(e, t) {
    return this.random.float(e, t);
  }
  /**
   * Ensures `spaceSize` is always a positive number >= 2 (required for Math.log2).
   */
  adjustSpaceSize(e) {
    this.adjustedSpaceSize = Number.isFinite(e) && e > 0 ? Math.max(2, e) : E.spaceSize;
  }
  /**
   * Sets the WebGL texture size limit for use in atlas creation and other texture operations.
   */
  setWebGLMaxTextureSize(e) {
    this.webglMaxTextureSize = e;
  }
  updateScreenSize(e, t) {
    const { adjustedSpaceSize: i } = this;
    this.screenSize = [e, t], this.scalePointX.domain([0, i]).range([(e - i) / 2, (e + i) / 2]), this.scalePointY.domain([i, 0]).range([(t - i) / 2, (t + i) / 2]);
  }
  scaleX(e) {
    return this.scalePointX(e);
  }
  scaleY(e) {
    return this.scalePointY(e);
  }
  setHoveredPointRingColor(e) {
    const t = q(e);
    this.hoveredPointRingColor[0] = t[0], this.hoveredPointRingColor[1] = t[1], this.hoveredPointRingColor[2] = t[2];
  }
  setFocusedPointRingColor(e) {
    const t = q(e);
    this.focusedPointRingColor[0] = t[0], this.focusedPointRingColor[1] = t[1], this.focusedPointRingColor[2] = t[2];
  }
  setOutlinedPointRingColor(e) {
    if (this.outlinedPointRingShade = e === "auto" ? 0 : e === "darken" ? -1 : e === "lighten" ? 1 : 2, this.outlinedPointRingShade !== 2) return;
    const t = q(e);
    this.outlinedPointRingColor[0] = t[0], this.outlinedPointRingColor[1] = t[1], this.outlinedPointRingColor[2] = t[2], this.outlinedPointRingColor[3] = t[3];
  }
  setPointDefaultStrokeColor(e) {
    e === "auto" || e === "darken" || e === "lighten" ? (this.pointDefaultStrokeShade = e === "auto" ? 0 : e === "darken" ? -1 : 1, this.pointDefaultStrokeRgba = void 0) : (this.pointDefaultStrokeShade = 0, this.pointDefaultStrokeRgba = q(e));
  }
  setHighlightedPointSet(e, t) {
    this.highlightedPointSet = this._updateMask(this.highlightedPointSet, e, t);
  }
  setOutlinedPointSet(e, t) {
    this.outlinedPointSet = this._updateMask(this.outlinedPointSet, e, t);
  }
  /** Refill an existing mask in place, or drop it when the index list is cleared. */
  _updateMask(e, t, i) {
    if (!t) return;
    const n = e ?? new Ee();
    return n.set(t, i), n;
  }
  setGreyoutPointColor(e) {
    if (e === void 0) {
      this.greyoutPointColor = [-1, -1, -1, -1];
      return;
    }
    const t = q(e);
    this.greyoutPointColor[0] = t[0], this.greyoutPointColor[1] = t[1], this.greyoutPointColor[2] = t[2], this.greyoutPointColor[3] = t[3];
  }
  updateLinkHoveringEnabled(e) {
    this.isLinkHoveringEnabled = !!(e.onLinkClick || e.onLinkContextMenu || e.onLinkMouseOver || e.onLinkMouseOut), this.isLinkHoveringEnabled || (this.hoveredLinkIndex = void 0);
  }
  setHoveredLinkColor(e) {
    if (e === void 0) {
      this.hoveredLinkColor = [-1, -1, -1, -1];
      return;
    }
    const t = q(e);
    this.hoveredLinkColor[0] = t[0], this.hoveredLinkColor[1] = t[1], this.hoveredLinkColor[2] = t[2], this.hoveredLinkColor[3] = t[3];
  }
  setFocusedPoint(e) {
    e !== void 0 ? this.focusedPoint = { index: e } : this.focusedPoint = void 0;
  }
  addAlpha(e) {
    return (this.alphaTarget - this.alpha) * this.alphaDecay(e);
  }
}
function Z(h, e, t) {
  const i = (c = 0) => Number.isFinite(c) ? Math.min(1, Math.max(0, c)) : 0;
  let n = i(t == null ? void 0 : t.left) * h, s = i(t == null ? void 0 : t.right) * h, o = i(t == null ? void 0 : t.top) * e, r = i(t == null ? void 0 : t.bottom) * e;
  const a = Math.min(1, Math.max(0, h - 1) / (n + s || 1)), l = Math.min(1, Math.max(0, e - 1) / (o + r || 1));
  return n *= a, s *= a, o *= l, r *= l, {
    width: Math.max(1, h - n - s),
    height: Math.max(1, e - o - r),
    centerX: (h + n - s) / 2,
    centerY: (e + o - r) / 2
  };
}
const ui = (h) => typeof h == "function", It = (h) => Array.isArray(h), fi = (h) => h instanceof Object, pi = (h) => h instanceof Object ? h.constructor.name !== "Function" && h.constructor.name !== "Object" : !1, xs = (h) => fi(h) && !It(h) && !ui(h) && !pi(h);
function q(h) {
  let e;
  if (It(h))
    e = h;
  else {
    const t = $t(h), i = t == null ? void 0 : t.rgb();
    e = [
      ((i == null ? void 0 : i.r) ?? 0) / 255,
      ((i == null ? void 0 : i.g) ?? 0) / 255,
      ((i == null ? void 0 : i.b) ?? 0) / 255,
      (t == null ? void 0 : t.opacity) ?? 1
    ];
  }
  return e;
}
function mi(h, e, t) {
  return 0.2126 * h + 0.7152 * e + 0.0722 * t;
}
function N(h, e, t = 0, i = 0, n, s) {
  return h.readPixelsToArrayWebGL(e, {
    sourceX: t,
    sourceY: i,
    sourceWidth: n,
    sourceHeight: s
  });
}
function gi() {
  const h = new Uint32Array(2);
  return crypto.getRandomValues(h), Array.from(h, (e) => e.toString(36).padStart(7, "0")).join("");
}
function et(h, e) {
  const t = [], i = Math.min(h.length / 4, e ?? 1 / 0);
  for (let n = 0; n < i; n += 1)
    h[n * 4] !== 0 && t.push(n);
  return t;
}
function Oe(h, e) {
  switch (h.info.type) {
    case "webgl": {
      const t = h.gl, i = t.getParameter(t.ALIASED_POINT_SIZE_RANGE);
      return ((i == null ? void 0 : i[1]) ?? Fe) / e;
    }
    case "webgpu":
      return Fe / e;
    default:
      return Fe / e;
  }
}
function j(h, e, t) {
  return Math.min(Math.max(h, e), t);
}
function J(h) {
  return h != null && !Number.isNaN(h);
}
function ie(h, e, t = 2) {
  const i = e * t;
  return Number.isNaN(h[i]) || Number.isNaN(h[i + 1]) ? !0 : t === 3 && Number.isNaN(h[i + 2]);
}
function vi(h, e) {
  return Qt.sanitize(h, {
    // Default configuration: allow common safe HTML elements and attributes
    ALLOWED_TAGS: ["a", "b", "i", "em", "strong", "span", "div", "p", "br"],
    ALLOWED_ATTR: ["href", "target", "class", "id", "style"],
    ALLOW_DATA_ATTR: !1,
    ...e
  });
}
var Rt = /* @__PURE__ */ ((h) => (h[h.Circle = 0] = "Circle", h[h.Square = 1] = "Square", h[h.Triangle = 2] = "Triangle", h[h.Diamond = 3] = "Diamond", h[h.Pentagon = 4] = "Pentagon", h[h.Hexagon = 5] = "Hexagon", h[h.Star = 6] = "Star", h[h.Cross = 7] = "Cross", h[h.None = 8] = "None", h))(Rt || {}), At = /* @__PURE__ */ ((h) => (h[h.Solid = 0] = "Solid", h[h.Dashed = 1] = "Dashed", h[h.Dotted = 2] = "Dotted", h))(At || {});
const tt = (h) => {
  if (!h) return;
  const { offsets: e, neighbors: t, linkIndices: i } = h, n = new Array(e.length - 1).fill(void 0);
  for (let s = 0; s < n.length; s++) {
    const o = e[s], r = e[s + 1];
    if (o === r) continue;
    const a = new Array(r - o);
    for (let l = o; l < r; l++) a[l - o] = [t[l], i[l]];
    n[s] = a;
  }
  return n;
};
class xi {
  constructor(e) {
    this.inputPointDimensions = 2, this.inputClusterPositionsDimensions = 2, this.inputPointAttractorDimensions = 2, this.pinnedPointIndicesDirty = !1, this.usesDefaultStrokeColors = !1, this.usesDefaultStrokeWidths = !1, this.pointDimensions = 2, this.sourcePointsNumber = 0, this.targetPointsNumber = 0, this.clusterPositionsDimensions = 2, this._areLinksByPointStale = !0, this._isPointRenderOrderStale = !0, this._config = e;
  }
  get inputPinnedPoints() {
    var e;
    return this.pinnedPointIndicesDirty && (this.pinnedPointIndices = (e = this.pinnedPointSet) != null && e.size ? Array.from(this.pinnedPointSet) : void 0, this.pinnedPointIndicesDirty = !1), this.pinnedPointIndices;
  }
  set inputPinnedPoints(e) {
    this.pinnedPointIndices = e, this.pinnedPointSet = void 0, this.pinnedPointIndicesDirty = !1;
  }
  setPointPinned(e, t) {
    this.pinnedPointSet || (this.pinnedPointSet = new Set(this.pinnedPointIndices)), t !== this.pinnedPointSet.has(e) && (t ? this.pinnedPointSet.add(e) : this.pinnedPointSet.delete(e), this.pinnedPointIndicesDirty = !0);
  }
  isPointPinned(e) {
    return this.pinnedPointSet || (this.pinnedPointSet = new Set(this.pinnedPointIndices)), this.pinnedPointSet.has(e);
  }
  get pointsNumber() {
    return this.pointPositions && Math.trunc(this.pointPositions.length / this.pointDimensions);
  }
  get inputLinks() {
    return this._inputLinks;
  }
  set inputLinks(e) {
    this._inputLinks = e, this._areLinksByPointStale = !0;
  }
  /**
   * Raw draw order from `setPointRenderOrder`. Assigning, even the same array again,
   * re-resolves `pointRenderOrder` on the next `update()`.
   */
  get inputPointRenderOrder() {
    return this._inputPointRenderOrder;
  }
  set inputPointRenderOrder(e) {
    this._inputPointRenderOrder = e, this._isPointRenderOrderStale = !0;
  }
  /**
   * `[targetIndex, linkIndex]` pairs per source point, `undefined` for a point with no links.
   * @deprecated Read `linksBySource` instead. This builds one array per link on first read.
   */
  get sourceIndexToTargetIndices() {
    return this._sourceIndexToTargetIndices ?? (this._sourceIndexToTargetIndices = tt(this.linksBySource)), this._sourceIndexToTargetIndices;
  }
  /**
   * `[sourceIndex, linkIndex]` pairs per target point, `undefined` for a point with no links.
   * @deprecated Read `linksByTarget` instead. This builds one array per link on first read.
   */
  get targetIndexToSourceIndices() {
    return this._targetIndexToSourceIndices ?? (this._targetIndexToSourceIndices = tt(this.linksByTarget)), this._targetIndexToSourceIndices;
  }
  /**
   * Parsed `pointDefaultColor`, cached between updates (`updatePointColor`
   * invalidates it, so config changes are picked up). Public so the draw pass can
   * feed it to the shader's `pointDefaultColor` uniform without re-parsing the
   * config color string every frame.
   */
  get defaultRgba() {
    return this._defaultRgba ?? (this._defaultRgba = q(this._config.pointDefaultColor)), this._defaultRgba;
  }
  get linksNumber() {
    return this.links && Math.trunc(this.links.length / 2);
  }
  /**
   * Reports whether any point's absence (`NaN` position) differs between the applied
   * positions and the pending input, over their shared length — i.e. whether the pending
   * update removes (`real → NaN`) or revives (`NaN → real`) a point. Slots beyond the
   * shared length don't count: a slot that enters already absent has nothing to fade,
   * and a dropped slot no longer exists.
   */
  hasPointAbsenceChanged() {
    const e = this.pointPositions, t = this.inputPointPositions;
    if (!e || !t || e === t) return !1;
    const i = this.pointDimensions, n = this.inputPointDimensions, s = Math.min(e.length / i, t.length / n);
    for (let o = 0; o < s; o++)
      if (ie(e, o, i) !== ie(t, o, n)) return !0;
    return !1;
  }
  /** Whether the point at `index` was removed (its position is `NaN`). */
  isPointAbsent(e) {
    return this.pointPositions ? ie(this.pointPositions, e, this.pointDimensions) : !1;
  }
  updatePoints() {
    const e = this.inputPointPositions ? this.inputPointPositions.length % this.inputPointDimensions : 0;
    this.inputPointPositions !== void 0 && e !== 0 && (console.warn(`Invalid point positions length: ${this.inputPointPositions.length}. The array must hold ${this.inputPointDimensions} coordinates per point — the trailing ${e} value(s) were ignored.`), this.inputPointPositions = this.inputPointPositions.subarray(0, this.inputPointPositions.length - e)), this.pointPositions !== this.inputPointPositions && (this.sourcePointsNumber = this.pointPositions ? Math.trunc(this.pointPositions.length / this.pointDimensions) : 0, this.pointPositions = this.inputPointPositions, this.pointDimensions = this.inputPointDimensions, this.targetPointsNumber = this.pointPositions ? Math.trunc(this.pointPositions.length / this.pointDimensions) : 0);
  }
  /**
   * Updates the point colors based on the input data or default config value.
   */
  updatePointColor() {
    if (this.pointsNumber === void 0) {
      this.pointColors = void 0;
      return;
    }
    this._defaultRgba = void 0, this.inputPointColors === void 0 || this.inputPointColors.length / 4 !== this.pointsNumber ? this.pointColors = new Float32Array(this.pointsNumber * 4).fill(NaN) : this.pointColors = this.inputPointColors;
  }
  /**
   * Resolves one color channel of a point the way the draw shader does: a `NaN`
   * channel means the exit default (transparent) for an **absent** point, the
   * config default otherwise. The CPU mirror of the shader rule, for consumers
   * that read colors outside the GPU.
   */
  getResolvedPointColorChannel(e, t) {
    var n;
    const i = (n = this.pointColors) == null ? void 0 : n[e * 4 + t];
    return J(i) ? i : this.isPointAbsent(e) ? Ae : this.defaultRgba[t];
  }
  /**
   * Updates the point sizes based on the input data or default config value.
   */
  updatePointSize() {
    if (this.pointsNumber === void 0) {
      this.pointSizes = void 0;
      return;
    }
    this.inputPointSizes === void 0 || this.inputPointSizes.length !== this.pointsNumber ? this.pointSizes = new Float32Array(this.pointsNumber).fill(NaN) : this.pointSizes = this.inputPointSizes;
  }
  /**
   * Resolves a point's size the way the draw shader does: `NaN` means the exit
   * default (`0`) for an **absent** point, the config default otherwise. The CPU
   * mirror of the shader rule, for consumers that read sizes outside the GPU
   * (collision, hover ring, read-back).
   */
  getResolvedPointSize(e) {
    var i;
    const t = (i = this.pointSizes) == null ? void 0 : i[e];
    return J(t) ? t : this.isPointAbsent(e) ? Ve : this._config.pointDefaultSize;
  }
  /**
   * Per-point stroke colors. Like colors: no resolution here — the draw shader treats a
   * `NaN` channel as "use the `pointDefaultStrokeColor` rule", and a missing or mismatched
   * input becomes an all-NaN array.
   */
  updatePointStrokeColor() {
    var e;
    if (this.pointsNumber === void 0) {
      this.pointStrokeColors = void 0;
      return;
    }
    this.inputPointStrokeColors === void 0 || this.inputPointStrokeColors.length / 4 !== this.pointsNumber ? ((!this.usesDefaultStrokeColors || ((e = this.pointStrokeColors) == null ? void 0 : e.length) !== this.pointsNumber * 4) && (this.pointStrokeColors = new Float32Array(this.pointsNumber * 4).fill(NaN)), this.usesDefaultStrokeColors = !0) : (this.pointStrokeColors = this.inputPointStrokeColors, this.usesDefaultStrokeColors = !1);
  }
  /**
   * Per-point stroke widths. Like sizes: no resolution here — the draw shader treats `NaN`
   * as "use `pointDefaultStrokeWidth`", and a missing or mismatched input becomes all-NaN.
   */
  updatePointStrokeWidth() {
    var e;
    if (this.pointsNumber === void 0) {
      this.pointStrokeWidths = void 0;
      return;
    }
    this.inputPointStrokeWidths === void 0 || this.inputPointStrokeWidths.length !== this.pointsNumber ? ((!this.usesDefaultStrokeWidths || ((e = this.pointStrokeWidths) == null ? void 0 : e.length) !== this.pointsNumber) && (this.pointStrokeWidths = new Float32Array(this.pointsNumber).fill(NaN)), this.usesDefaultStrokeWidths = !0) : (this.pointStrokeWidths = this.inputPointStrokeWidths, this.usesDefaultStrokeWidths = !1);
  }
  /**
   * Updates the point shapes based on the input data or default config value.
   * Images are rendered above shapes.
   */
  updatePointShape() {
    if (this.pointsNumber === void 0) {
      this.pointShapes = void 0;
      return;
    }
    const { pointDefaultShape: e } = this._config, t = typeof e == "string" ? Number(e) : e, i = Number.isInteger(t) && t >= 0 && t <= 8 ? t : E.pointDefaultShape;
    if (this.inputPointShapes === void 0 || this.inputPointShapes.length !== this.pointsNumber)
      this.pointShapes = new Float32Array(this.pointsNumber).fill(i);
    else {
      this.pointShapes = new Float32Array(this.inputPointShapes);
      const n = this.pointShapes;
      for (let s = 0; s < n.length; s++) {
        const o = n[s] ?? -1;
        (!Number.isInteger(o) || o < 0 || o > 8) && (n[s] = i);
      }
    }
  }
  /**
   * Updates the point image indices based on the input data or default value (-1 for no image).
   */
  updatePointImageIndices() {
    if (this.pointsNumber === void 0) {
      this.pointImageIndices = void 0;
      return;
    }
    if (this.inputPointImageIndices === void 0 || this.inputPointImageIndices.length !== this.pointsNumber)
      this.pointImageIndices = new Float32Array(this.pointsNumber).fill(-1);
    else {
      const e = new Float32Array(this.inputPointImageIndices);
      for (let t = 0; t < e.length; t++) {
        const i = e[t], n = i === void 0 ? NaN : i;
        !Number.isFinite(n) || n < 0 ? e[t] = -1 : e[t] = Math.trunc(n);
      }
      this.pointImageIndices = e;
    }
  }
  /**
   * Updates the point image sizes based on the input data or default to point sizes.
   */
  updatePointImageSizes() {
    if (this.pointsNumber === void 0) {
      this.pointImageSizes = void 0;
      return;
    }
    if (this.inputPointImageSizes === void 0 || this.inputPointImageSizes.length !== this.pointsNumber) {
      this.pointImageSizes = new Float32Array(this.pointsNumber);
      for (let e = 0; e < this.pointsNumber; e++) this.pointImageSizes[e] = this.getResolvedPointSize(e);
    } else {
      this.pointImageSizes = new Float32Array(this.inputPointImageSizes);
      for (let e = 0; e < this.pointImageSizes.length; e++)
        J(this.pointImageSizes[e]) || (this.pointImageSizes[e] = this.getResolvedPointSize(e));
    }
  }
  /**
   * Resolves `inputPointRenderOrder` into `pointRenderOrder`, a full back-to-front
   * permutation of the point indices. The input may list only some points: those are
   * drawn on top in the listed order, and every unlisted point goes underneath them in
   * index order. An index listed more than once takes its last position; entries that
   * aren't point indices are ignored. An order that resolves to plain index order leaves
   * `pointRenderOrder` undefined, so rendering takes the unindexed path.
   * The O(n) rebuild runs only when the input is reassigned or the point count changes.
   */
  updatePointRenderOrder() {
    if (!this._isPointRenderOrderStale && this._pointRenderOrderPointsNumber === this.pointsNumber) return;
    this._isPointRenderOrderStale = !1, this._pointRenderOrderPointsNumber = this.pointsNumber;
    const e = this.pointsNumber ?? 0, t = this._inputPointRenderOrder;
    if (!t || t.length === 0 || e === 0) {
      this.pointRenderOrder = void 0;
      return;
    }
    const i = new Uint32Array(e), n = new Uint8Array(e);
    let s = e;
    for (let a = t.length - 1; a >= 0; a--) {
      const l = t[a];
      !this.isPointIndex(l) || n[l] || (n[l] = 1, i[--s] = l);
    }
    let o = 0;
    for (let a = 0; a < e && o < s; a++)
      n[a] || (i[o++] = a);
    let r = !0;
    for (let a = 0; a < e; a++)
      if (i[a] !== a) {
        r = !1;
        break;
      }
    this.pointRenderOrder = r ? void 0 : i;
  }
  /**
   * True when `index` addresses a real point. Link endpoints come straight from
   * the caller, so they may be out of range, negative or fractional.
   */
  isPointIndex(e) {
    return e !== void 0 && Number.isInteger(e) && e >= 0 && e < (this.pointsNumber ?? 0);
  }
  updateLinks() {
    this.inputLinks !== void 0 && this.inputLinks.length % 2 !== 0 && (console.warn(`Invalid links length: ${this.inputLinks.length}. The array must hold [source, target] pairs — the trailing value was ignored.`), this.inputLinks = this.inputLinks.subarray(0, this.inputLinks.length - 1)), this.links = this.inputLinks;
  }
  /**
   * Updates the link colors based on the input data or default config value.
   */
  updateLinkColor() {
    if (this.linksNumber === void 0) {
      this.linkColors = void 0;
      return;
    }
    const e = q(this._config.linkDefaultColor);
    if (this.inputLinkColors === void 0 || this.inputLinkColors.length / 4 !== this.linksNumber) {
      this.linkColors = new Float32Array(this.linksNumber * 4);
      for (let t = 0; t < this.linkColors.length / 4; t++)
        this.linkColors[t * 4] = e[0], this.linkColors[t * 4 + 1] = e[1], this.linkColors[t * 4 + 2] = e[2], this.linkColors[t * 4 + 3] = e[3];
    } else {
      this.linkColors = this.inputLinkColors;
      for (let t = 0; t < this.linkColors.length / 4; t++)
        J(this.linkColors[t * 4]) || (this.linkColors[t * 4] = e[0]), J(this.linkColors[t * 4 + 1]) || (this.linkColors[t * 4 + 1] = e[1]), J(this.linkColors[t * 4 + 2]) || (this.linkColors[t * 4 + 2] = e[2]), J(this.linkColors[t * 4 + 3]) || (this.linkColors[t * 4 + 3] = e[3]);
    }
  }
  /**
   * Updates the link width based on the input data or default config value.
   */
  updateLinkWidth() {
    if (this.linksNumber === void 0) {
      this.linkWidths = void 0;
      return;
    }
    const e = this._config.linkDefaultWidth;
    if (this.inputLinkWidths === void 0 || this.inputLinkWidths.length !== this.linksNumber)
      this.linkWidths = new Float32Array(this.linksNumber).fill(e);
    else {
      this.linkWidths = this.inputLinkWidths;
      for (let t = 0; t < this.linkWidths.length; t++)
        J(this.linkWidths[t]) || (this.linkWidths[t] = e);
    }
  }
  /**
   * Updates the link styles (stroke patterns) based on the input data or default config value.
   */
  updateLinkStyles() {
    if (this.linksNumber === void 0) {
      this.linkStyles = void 0;
      return;
    }
    const { linkDefaultStyle: e } = this._config, t = typeof e == "string" ? Number(e) : e, i = Number.isInteger(t) && t >= 0 && t <= 2 ? t : E.linkDefaultStyle;
    if (this.inputLinkStyles === void 0 || this.inputLinkStyles.length !== this.linksNumber)
      this.linkStyles = new Float32Array(this.linksNumber).fill(i);
    else {
      this.linkStyles = new Float32Array(this.inputLinkStyles);
      const n = this.linkStyles;
      for (let s = 0; s < n.length; s++) {
        const o = n[s] ?? -1;
        (!Number.isInteger(o) || o < 0 || o > 2) && (n[s] = i);
      }
    }
  }
  /**
   * Updates the link arrows based on the input data or default config value.
   */
  updateArrows() {
    if (this.linksNumber === void 0) {
      this.linkArrows = void 0;
      return;
    }
    const e = this._config.linkDefaultArrows;
    this.linkArrowsBoolean === void 0 || this.linkArrowsBoolean.length !== this.linksNumber ? this.linkArrows = new Array(this.linksNumber).fill(+e) : this.linkArrows = this.linkArrowsBoolean.map((t) => +t);
  }
  updateLinkStrength() {
    this.linksNumber === void 0 && (this.linkStrength = void 0), this.inputLinkStrength === void 0 || this.inputLinkStrength.length !== this.linksNumber ? this.linkStrength = void 0 : this.linkStrength = this.inputLinkStrength;
  }
  updateClusters() {
    if (this.pointsNumber === void 0) {
      this.pointClusters = void 0, this.clusterPositions = void 0;
      return;
    }
    this.inputPointClusters === void 0 || this.inputPointClusters.length !== this.pointsNumber ? this.pointClusters = void 0 : this.pointClusters = this.inputPointClusters, this.inputClusterPositions === void 0 ? this.clusterPositions = void 0 : (this.clusterPositions = this.inputClusterPositions, this.clusterPositionsDimensions = this.inputClusterPositionsDimensions), this.inputClusterStrength === void 0 || this.inputClusterStrength.length !== this.pointsNumber ? this.clusterStrength = void 0 : this.clusterStrength = this.inputClusterStrength;
  }
  /**
   * Updates the per-point attractors and strengths from the input data.
   * Like the other channels, a mismatched length disables the channel instead of
   * reading another point's data; the caller's arrays are never edited.
   */
  updateAttractors() {
    if (this.pointsNumber === void 0) {
      this.pointAttractors = void 0, this.pointAttractorStrength = void 0;
      return;
    }
    this.inputPointAttractors === void 0 || this.inputPointAttractors.length !== this.pointsNumber * this.inputPointAttractorDimensions ? this.pointAttractors = void 0 : this.pointAttractors = this.inputPointAttractors, this.inputPointAttractorStrength === void 0 || this.inputPointAttractorStrength.length !== this.pointsNumber ? this.pointAttractorStrength = void 0 : this.pointAttractorStrength = this.inputPointAttractorStrength;
  }
  update() {
    this.updatePoints(), this.updatePointColor(), this.updatePointSize(), this.updatePointStrokeColor(), this.updatePointStrokeWidth(), this.updatePointShape(), this.updatePointImageIndices(), this.updatePointImageSizes(), this.updatePointRenderOrder(), this.updateLinks(), this.updateLinkColor(), this.updateLinkWidth(), this.updateArrows(), this.updateLinkStyles(), this.updateLinkStrength(), this.updateClusters(), this.updateAttractors(), (this._areLinksByPointStale || this._linksByPointPointsNumber !== this.pointsNumber) && (this._groupLinksByPoint(), this._calculateDegrees());
  }
  /**
   * Returns unique point indices that are neighbors of the given point(s) —
   * i.e., connected by a link in either direction.
   * @param pointIndices - A single point index or an array of point indices.
   * @returns Array of neighboring point indices.
   */
  getNeighboringPointIndices(e) {
    const t = Array.isArray(e) ? e : [e], i = /* @__PURE__ */ new Set(), n = [this.linksBySource, this.linksByTarget];
    for (const s of t)
      if (this.isPointIndex(s))
        for (const o of n) {
          if (!o) continue;
          const { offsets: r, neighbors: a } = o, l = r[s + 1];
          for (let c = r[s]; c < l; c++) i.add(a[c]);
        }
    return [...i];
  }
  /**
   * Returns unique link indices where both the source and target endpoints
   * are within the given point(s). Only links fully contained in the set are returned.
   * @param pointIndices - A single point index or an array of point indices.
   * @returns Array of link indices connecting points within the provided set.
   */
  getConnectedLinkIndices(e) {
    const t = Array.isArray(e) ? e : [e], i = new Set(t), n = [];
    if (!this.linksBySource) return n;
    const { offsets: s, neighbors: o, linkIndices: r } = this.linksBySource;
    for (const a of i) {
      if (!this.isPointIndex(a)) continue;
      const l = s[a + 1];
      for (let c = s[a]; c < l; c++)
        i.has(o[c]) && n.push(r[c]);
    }
    return n;
  }
  /**
   * Returns unique point indices at the endpoints (source and target) of the given link(s).
   * @param linkIndices - A single link index or an array of link indices.
   * @returns Array of point indices at the ends of the provided links.
   */
  getConnectedPointIndices(e) {
    const t = Array.isArray(e) ? e : [e], i = /* @__PURE__ */ new Set();
    if (this.links === void 0) return [];
    const n = this.linksNumber ?? 0;
    for (const s of t) {
      if (!Number.isInteger(s) || s < 0 || s >= n) continue;
      const o = this.links[s * 2], r = this.links[s * 2 + 1];
      !this.isPointIndex(o) || !this.isPointIndex(r) || (i.add(o), i.add(r));
    }
    return [...i];
  }
  _groupLinksByPoint() {
    const { links: e, linksNumber: t, pointsNumber: i } = this;
    if (this._areLinksByPointStale = !1, this._linksByPointPointsNumber = i, this._sourceIndexToTargetIndices = void 0, this._targetIndexToSourceIndices = void 0, e === void 0 || t === void 0 || i === void 0) {
      this.linksBySource = void 0, this.linksByTarget = void 0;
      return;
    }
    const n = new Uint32Array(i + 1), s = new Uint32Array(i + 1);
    for (let d = 0; d < t; d++) {
      const u = e[d * 2], f = e[d * 2 + 1];
      !this.isPointIndex(u) || !this.isPointIndex(f) || (n[u + 1] = n[u + 1] + 1, s[f + 1] = s[f + 1] + 1);
    }
    for (let d = 0; d < i; d++)
      n[d + 1] = n[d + 1] + n[d], s[d + 1] = s[d + 1] + s[d];
    const o = n[i], r = { offsets: n, neighbors: new Uint32Array(o), linkIndices: new Uint32Array(o) }, a = { offsets: s, neighbors: new Uint32Array(o), linkIndices: new Uint32Array(o) }, l = n.slice(0, i), c = s.slice(0, i);
    for (let d = 0; d < t; d++) {
      const u = e[d * 2], f = e[d * 2 + 1];
      if (!this.isPointIndex(u) || !this.isPointIndex(f)) continue;
      const p = l[u];
      l[u] = p + 1, r.neighbors[p] = f, r.linkIndices[p] = d;
      const m = c[f];
      c[f] = m + 1, a.neighbors[m] = u, a.linkIndices[m] = d;
    }
    this.linksBySource = r, this.linksByTarget = a;
  }
  _calculateDegrees() {
    var n, s;
    const e = this.pointsNumber;
    if (e === void 0) {
      this.degree = void 0, this.inDegree = void 0, this.outDegree = void 0;
      return;
    }
    this.degree = new Array(e).fill(0), this.inDegree = new Array(e).fill(0), this.outDegree = new Array(e).fill(0);
    const t = (n = this.linksBySource) == null ? void 0 : n.offsets, i = (s = this.linksByTarget) == null ? void 0 : s.offsets;
    if (!(!t || !i))
      for (let o = 0; o < e; o++) {
        const r = i[o + 1] - i[o], a = t[o + 1] - t[o];
        this.inDegree[o] = r, this.outDegree[o] = a, this.degree[o] = r + a;
      }
  }
}
var F = /* @__PURE__ */ ((h) => (h.Positions = "positions", h.PointColors = "pointColors", h.PointSizes = "pointSizes", h.PointStrokeColors = "pointStrokeColors", h.PointStrokeWidths = "pointStrokeWidths", h.LinkColors = "linkColors", h.LinkWidths = "linkWidths", h))(F || {}), Lt = /* @__PURE__ */ ((h) => (h.Linear = "linear", h.QuadIn = "quad-in", h.QuadOut = "quad-out", h.QuadInOut = "quad-in-out", h.CubicIn = "cubic-in", h.CubicOut = "cubic-out", h.CubicInOut = "cubic-in-out", h.SinIn = "sin-in", h.SinOut = "sin-out", h.SinInOut = "sin-in-out", h.ExpIn = "exp-in", h.ExpOut = "exp-out", h.ExpInOut = "exp-in-out", h.CircleIn = "circle-in", h.CircleOut = "circle-out", h.CircleInOut = "circle-in-out", h))(Lt || {});
const Si = {
  linear: zt,
  "quad-in": Dt,
  "quad-out": Tt,
  "quad-in-out": Re,
  "cubic-in": Kt,
  "cubic-out": Yt,
  "cubic-in-out": Zt,
  "sin-in": jt,
  "sin-out": Xt,
  "sin-in-out": qt,
  "exp-in": Ht,
  "exp-out": Gt,
  "exp-in-out": Wt,
  "circle-in": Vt,
  "circle-out": Ot,
  "circle-in-out": Et
};
class Pi {
  constructor(e) {
    this.progress = 1, this.startTime = 0, this.pendingProperties = /* @__PURE__ */ new Set(), this.activeProperties = /* @__PURE__ */ new Set(), this.activeDuration = 0, this.config = e;
  }
  /**
   * Duration (ms) the next `start()` will use: the render override if armed, else the config
   * default. `0` means snap. `start()` resolves through this same getter, so predicting
   * animate vs. snap before it runs always matches what it does.
   */
  get duration() {
    return this.overrideDuration ?? this.config.transitionDuration;
  }
  /** True while one or more properties are queued via `queue()` awaiting `start()`. */
  get isPending() {
    return this.pendingProperties.size > 0;
  }
  /** True between `start()` and the end of the cycle. */
  get isActive() {
    return this.activeProperties.size > 0;
  }
  /**
   * Overrides `config.transitionDuration` for the transition this render will start, for this
   * render only. `undefined` (or a non-finite value) falls back to config. Called by `render()`
   * before the update pipeline runs, and consumed by `start()`.
   */
  setDurationOverride(e) {
    this.overrideDuration = e !== void 0 && Number.isFinite(e) ? e : void 0;
  }
  /** Reports whether a specific property is queued and awaiting `start()`. */
  isPendingFor(e) {
    return this.pendingProperties.has(e);
  }
  /** Reports whether a specific property is part of the active cycle. */
  isActiveFor(e) {
    return this.activeProperties.has(e);
  }
  /** Queues a property for the next transition cycle. */
  queue(e) {
    this.pendingProperties.add(e);
  }
  dequeueAll() {
    this.pendingProperties.clear();
  }
  /** Removes a property from the pending queue without affecting the active cycle. */
  dequeue(e) {
    this.pendingProperties.delete(e);
  }
  /**
   * Starts a queued transition cycle.
   *
   * - No pending queue → no-op.
   * - `duration > 0` → begin cycle; fire `onTransitionStart`.
   * - `duration <= 0` → pending is discarded; no cycle begins.
   *
   * In either non-no-op path, any active cycle is reported as interrupted
   * via `onTransitionEnd(true)` before the new state takes effect.
   *
   * Uses the render override from `setDurationOverride()` (if any), else
   * `config.transitionDuration`, and clears the override so it applies once.
   */
  start() {
    var t, i, n, s;
    const e = this.duration;
    if (this.overrideDuration = void 0, !!this.isPending) {
      if (e <= 0) {
        const o = this.isActive;
        this.pendingProperties.clear(), this.clearActiveCycle(), o && ((i = (t = this.config).onTransitionEnd) == null || i.call(t, !0));
        return;
      }
      this.isActive && this.end(!0), this.activeDuration = e, this.startTime = performance.now(), this.progress = 0, this.activeProperties = new Set(this.pendingProperties), this.pendingProperties.clear(), (s = (n = this.config).onTransitionStart) == null || s.call(n);
    }
  }
  /**
   * Advances the active cycle.
   *
   * - No active cycle → no-op.
   * - `transitionDuration <= 0` → end interrupted; fire `onTransitionEnd(true)`.
   * - Progress < 1 → update `progress`; fire `onTransition(eased)`.
   * - Progress reaches 1 → fire `onTransition(1)` then `onTransitionEnd(false)`.
   */
  step() {
    var n, s;
    if (!this.isActive) return;
    const e = this.activeDuration;
    if (e <= 0) {
      this.end(!0);
      return;
    }
    const t = Math.min((performance.now() - this.startTime) / e, 1), i = this.applyEasing(t);
    this.progress = i, (s = (n = this.config).onTransition) == null || s.call(n, i), t >= 1 && this.end(!1);
  }
  /**
   * Ends the active cycle.
   *
   * - No active cycle → no-op.
   * - Otherwise → fire `onTransitionEnd(interrupted)`.
   *
   * TODO: support per-property end.
   */
  end(e) {
    var t, i;
    this.isActive && (this.clearActiveCycle(), (i = (t = this.config).onTransitionEnd) == null || i.call(t, e));
  }
  /**
   * Clears all transition state — active cycle and pending queue — without
   * firing lifecycle callbacks. Unlike `end()`, also drops any properties
   * queued via `queue()`.
   */
  abort() {
    this.pendingProperties.clear(), this.overrideDuration = void 0, this.clearActiveCycle();
  }
  applyEasing(e) {
    return (Si[this.config.transitionEasing] ?? zt)(e);
  }
  /** Ends the active cycle, preserving any pending queue for the next `start()`. */
  clearActiveCycle() {
    this.startTime = 0, this.progress = 1, this.activeProperties.clear();
  }
}
const E = {
  // General
  enableSimulation: !0,
  enableRenderLoop: !0,
  transitionDuration: 800,
  transitionEasing: Lt.CubicInOut,
  backgroundColor: "#222222",
  /** Setting to 4096 because larger values crash the graph on iOS. More info: https://github.com/cosmosgl/graph/issues/203 */
  spaceSize: 4096,
  spaceDimensions: 2,
  // Points
  pointDefaultColor: "#b3b3b3",
  pointDefaultSize: 4,
  pointDefaultShape: Rt.Circle,
  pointOpacity: 1,
  pointGreyoutOpacity: void 0,
  pointGreyoutColor: void 0,
  pointSizeScale: 1,
  pointDefaultStrokeWidth: 0,
  pointDefaultStrokeColor: "auto",
  pointStrokeContrast: 0.03,
  pointOcclusionCulling: !0,
  pointDepthFade: 0.1,
  pointSphereShading: !1,
  scalePointsOnZoom: !1,
  // Point interaction
  hoveredPointCursor: "auto",
  renderHoveredPointRing: !1,
  hoveredPointRingColor: "white",
  focusedPointRingColor: "white",
  focusedPointIndex: void 0,
  highlightedPointIndices: void 0,
  outlinedPointIndices: void 0,
  outlinedPointRingColor: "white",
  outlinedPointRingContrast: 0.1,
  // Links
  renderLinks: !0,
  linkDefaultColor: "#666666",
  linkDefaultWidth: 1,
  linkDefaultStyle: At.Solid,
  linkDashLength: 8,
  linkDashGap: 4,
  linkColorInterpolateFromEndpoints: !1,
  linkOpacity: 1,
  linkGreyoutOpacity: 0.1,
  linkWidthScale: 1,
  scaleLinksOnZoom: !1,
  linkBlending: !0,
  curvedLinks: !1,
  curvedLinkSegments: 19,
  curvedLinkWeight: 0.8,
  curvedLinkControlPointDistance: 0.5,
  linkDefaultArrows: !1,
  linkArrowsSizeScale: 1,
  linkVisibilityDistanceRange: [50, 150],
  linkVisibilityMinTransparency: 0.25,
  // Link interaction
  hoveredLinkCursor: "auto",
  hoveredLinkColor: void 0,
  hoveredLinkWidthIncrease: 5,
  highlightedLinkIndices: void 0,
  focusedLinkIndex: void 0,
  focusedLinkWidthIncrease: 5,
  // Simulation
  simulationDecay: 5e3,
  simulationGravity: 0.25,
  simulationCenter: 0,
  simulationRepulsion: 1,
  simulationRepulsionQuality: "auto",
  simulationRepulsionSamples: void 0,
  simulationRepulsionTheta: 1.15,
  simulationLinkSpring: 1,
  simulationLinkDistance: 10,
  simulationLinkDistRandomVariationRange: [1, 1.2],
  simulationFriction: 0.85,
  simulationCluster: 0.1,
  simulationAttractor: 0.1,
  simulationCollision: 0,
  simulationCollisionRadius: void 0,
  simulationCollisionPadding: 0,
  simulationCollisionIterations: 1,
  simulationCollisionCooling: 0,
  simulationAlphaOnDrag: 0.3,
  // Simulation callbacks
  onSimulationStart: void 0,
  onSimulationTick: void 0,
  onSimulationEnd: void 0,
  onSimulationPause: void 0,
  onSimulationUnpause: void 0,
  // Transition callbacks
  onTransitionStart: void 0,
  onTransition: void 0,
  onTransitionEnd: void 0,
  onResize: void 0,
  // Interaction callbacks
  onClick: void 0,
  onPointClick: void 0,
  onLinkClick: void 0,
  onBackgroundClick: void 0,
  onContextMenu: void 0,
  onPointContextMenu: void 0,
  onLinkContextMenu: void 0,
  onBackgroundContextMenu: void 0,
  onMouseMove: void 0,
  onPointMouseOver: void 0,
  onPointMouseOut: void 0,
  onLinkMouseOver: void 0,
  onLinkMouseOut: void 0,
  // Zoom and pan callbacks
  onZoomStart: void 0,
  onZoom: void 0,
  onZoomEnd: void 0,
  on3DCameraUpdate: void 0,
  // Drag callbacks
  onDragStart: void 0,
  onDrag: void 0,
  onDragEnd: void 0,
  // Display
  showFPSMonitor: !1,
  pixelRatio: typeof window < "u" && window.devicePixelRatio || 2,
  // Zoom and pan
  enableZoom: !0,
  enableSimulationDuringZoom: !1,
  initialZoomLevel: void 0,
  // Drag
  enableDrag: !1,
  // Fit view
  fitViewOnInit: !0,
  fitViewDelay: 250,
  fitViewPadding: 0.1,
  fitViewDuration: 250,
  fitViewByPointsInRect: void 0,
  fitViewByPointIndices: void 0,
  // Sampling
  pointSamplingDistance: 100,
  linkSamplingDistance: 100,
  // Miscellaneous
  randomSeed: void 0,
  rescalePositions: void 0,
  attribution: "",
  // 3D camera
  cameraFov: 45,
  cameraRotationInertia: !0,
  viewPadding: void 0,
  cameraNear: void 0,
  cameraFar: void 0,
  cameraInitialPosition: void 0
}, yi = 0.7, ki = 0.95, Ve = 0, Ae = 0, Ie = 1, Be = 1.3;
var bi = /* @__PURE__ */ ((h) => (h.Auto = "auto", h.Darken = "darken", h.Lighten = "lighten", h))(bi || {}), We = /* @__PURE__ */ ((h) => (h.Auto = "auto", h.Precise = "precise", h.Fast = "fast", h))(We || {});
function je() {
  const h = {};
  for (const [e, t] of Object.entries(E))
    h[e] = Array.isArray(t) ? [...t] : t;
  return h;
}
function Ci(h) {
  Object.assign(h, je());
}
function ke(h, e, t = !1) {
  const i = {};
  for (const [n, s] of Object.entries(e))
    if (s !== void 0)
      i[n] = s;
    else if (t) {
      const o = E[n];
      i[n] = Array.isArray(o) ? [...o] : o;
    }
  Object.assign(h, i);
}
const Ti = `
  #gl-bench {
    position:absolute;
    right:0;
    top:0;
    z-index:1000;
    -webkit-user-select: none;
    -moz-user-select: none;
    user-select: none;
  }
  #gl-bench div {
    position: relative;
    display: block;
    margin: 4px;
    padding: 0 7px 0 10px;
    background: #5f69de;
    border-radius: 15px;
    cursor: pointer;
    opacity: 0.9;
  }
  #gl-bench svg {
    height: 60px;
    margin: 0 -1px;
  }
  #gl-bench text {
    font-size: 12px;
    font-family: Helvetica,Arial,sans-serif;
    font-weight: 700;
    dominant-baseline: middle;
    text-anchor: middle;
  }
  #gl-bench .gl-mem {
    font-size: 9px;
  }
  #gl-bench line {
    stroke-width: 5;
    stroke: #112211;
    stroke-linecap: round;
  }
  #gl-bench polyline {
    fill: none;
    stroke: #112211;
    stroke-linecap: round;
    stroke-linejoin: round;
    stroke-width: 3.5;
  }
  #gl-bench rect {
    fill: #8288e4;
  }
  #gl-bench .opacity {
    stroke: #8288e4;
  }
`;
class it {
  constructor(e, t) {
    this.container = t ?? document.body, this.destroy();
    const i = e.getContext("webgl") || e.getContext("experimental-webgl");
    this.bench = new ti(i, { css: Ti, dom: this.container });
  }
  begin() {
    var e;
    (e = this.bench) == null || e.begin("frame");
  }
  end(e) {
    var t, i;
    (t = this.bench) == null || t.end("frame"), (i = this.bench) == null || i.nextFrame(e);
  }
  destroy() {
    var e, t;
    this.bench = void 0, (e = this.container.querySelector(":scope > #gl-bench")) == null || e.remove(), (t = this.container.querySelector(":scope > #gl-bench-style")) == null || t.remove();
  }
}
const Di = (
  /* glsl */
  `
vec3 encodePickingColor(float index) {
  float i = index + 1.0;
  return vec3(mod(i, 256.0), mod(floor(i / 256.0), 256.0), floor(i / 65536.0)) / 255.0;
}
`
), Le = {
  name: "pickingColor",
  fs: Di
}, T = Object.freeze({
  blend: !1,
  depthWriteEnabled: !1,
  depthCompare: "always",
  stencilCompare: "always",
  cullMode: "none",
  frontFace: "ccw"
});
class Y {
  constructor(e, t, i, n, s) {
    this._debugRandomNumber = Math.floor(Math.random() * 1e3), this.device = e, this.config = t, this.store = i, this.data = n, s && (this.points = s);
  }
}
const zi = (
  /* glsl */
  `
vec2 conicParametricCurve(vec2 A, vec2 B, vec2 ControlPoint, float t, float w) {
  vec2 divident = (1.0 - t) * (1.0 - t) * A + 2.0 * (1.0 - t) * t * w * ControlPoint + t * t * B;
  float divisor = (1.0 - t) * (1.0 - t) + 2.0 * (1.0 - t) * t * w + t * t;
  return divident / divisor;
}

// 3D overload: the same rational quadratic Bezier evaluated component-wise for
// world-space curves (3D links bend within the plane facing the camera).
vec3 conicParametricCurve(vec3 A, vec3 B, vec3 ControlPoint, float t, float w) {
  vec3 divident = (1.0 - t) * (1.0 - t) * A + 2.0 * (1.0 - t) * t * w * ControlPoint + t * t * B;
  float divisor = (1.0 - t) * (1.0 - t) + 2.0 * (1.0 - t) * t * w + t * t;
  return divident / divisor;
}
`
), nt = {
  name: "conicParametricCurve",
  vs: zi
}, wi = (
  /* glsl */
  `
float focalNdc(mat4 m) {
  return length(cross(vec3(m[0][1], m[1][1], m[2][1]), vec3(m[0][3], m[1][3], m[2][3])));
}

float pxPerSpaceUnit(mat4 viewProjection, vec2 screen, float w) {
  return 0.5 * screen.y * focalNdc(viewProjection) / w;
}

vec3 cameraForward(mat4 viewProjection) {
  return vec3(viewProjection[0][3], viewProjection[1][3], viewProjection[2][3]);
}
`
), Pe = {
  name: "space3d",
  vs: wi
}, Fi = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec4 rgbaColor;
in vec2 pos;
in float arrowLength;
in float useArrow;
in float smoothing;
in float arrowWidthFactor;
in float linkIndex;
flat in float vLinkStyle;
flat in float vLinkDashSpan;
flat in float vLinkDashWidth;
flat in vec4 vEndpointColorA;
flat in vec4 vEndpointColorB;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform drawLineFragmentUniforms {
  float renderMode;
  float linkDashLength;
  float linkDashGap;
  float linkColorInterpolateFromEndpoints;
  float hoveredLinkIndex;
  vec4 hoveredLinkColor;
  // Trailing so existing std140 offsets stay stable when this field was added.
  float linkBlending;
  float pickingAlpha;
  float pickingIndexOffset;
} drawLineFrag;

#define renderMode drawLineFrag.renderMode
#define pickingAlpha drawLineFrag.pickingAlpha
#define pickingIndexOffset drawLineFrag.pickingIndexOffset
#define linkDashLength drawLineFrag.linkDashLength
#define linkDashGap drawLineFrag.linkDashGap
#define linkColorInterpolateFromEndpoints drawLineFrag.linkColorInterpolateFromEndpoints
#define hoveredLinkIndex drawLineFrag.hoveredLinkIndex
#define hoveredLinkColor drawLineFrag.hoveredLinkColor
#define linkBlending drawLineFrag.linkBlending
#else
// renderMode: 0.0 = normal rendering, 1.0 = index buffer rendering for picking
uniform float renderMode;
uniform float pickingAlpha;
uniform float pickingIndexOffset;
uniform float linkDashLength;
uniform float linkDashGap;
uniform float linkColorInterpolateFromEndpoints;
uniform float hoveredLinkIndex;
uniform vec4 hoveredLinkColor;
// 1.0 when config.linkBlending is on; 0.0 forces hard opaque edges (see main).
uniform float linkBlending;
#endif

out vec4 fragColor;

float map(float value, float min1, float max1, float min2, float max2) {
  return min2 + (value - min1) * (max2 - min2) / (max1 - min1);
}

// LinkStyle enum values (must match \`LinkStyle\` in modules/GraphData). Compared with
// exact equality, like the point shapes: the CPU sanitizer guarantees exact integers
// and vLinkStyle is flat, so an unknown future style matches nothing and renders solid.
const float LINK_STYLE_DASHED = 1.0;
const float LINK_STYLE_DOTTED = 2.0;

// Anti-aliased on/off mask for one dash period. \`phase\` is distance-along-line in px,
// \`on\` is the lit dash length, \`period\` is on + gap, \`aa\` is the smoothing half-width in px.
float strokeMask(float phase, float on, float period, float aa) {
  float m = mod(phase, period);
  return smoothstep(-aa, aa, m) * (1.0 - smoothstep(on - aa, on + aa, m));
}

void main() {
  // Geometric coverage (stroke / arrow / dash mask) before color alpha. Kept
  // separate so the unblended path can hard-cut the AA fringe without also
  // discarding intentionally translucent links.
  float coverage = 1.0;
  vec3 color = rgbaColor.rgb;

  // Arrowhead extent along the link (pos.x space) — used by the arrow rendering
  // and by the dash mask, which leaves the arrowhead solid.
  float end_arrow = 0.5 + arrowLength / 2.0;
  float start_arrow = end_arrow - arrowLength;

  // Gradient links: interpolate RGB from the source point color to the target point color
  // along the link. Opacity (visibility / greyout) still comes from rgbaColor.a.
  if (linkColorInterpolateFromEndpoints > 0.5) {
    color = mix(vEndpointColorA.rgb, vEndpointColorB.rgb, clamp(pos.x, 0.0, 1.0));
  }

  if (useArrow > 0.5) {
    // pos.y spans the quad, which is the arrow width plus a ramp. arrowWidthFactor is a fraction
    // of the arrow width alone, so edges derived from it scale by (1 - smoothing) = arrow / quad.
    float preRamp = 1.0 - smoothing;
    float bodyEdge = (0.5 - arrowWidthFactor / 2.0) * preRamp;
    float headBase = 0.5 * preRamp;
    // Body edge, ramp centred on it as for the plain stroke.
    float linkCoverage = smoothstep(bodyEdge + smoothing / 2.0, bodyEdge - smoothing / 2.0, abs(pos.y));
    float arrowCoverage = 1.0;
    if (pos.x > start_arrow && pos.x < start_arrow + arrowLength) {
      // Arrowhead taper, from headBase at its base to the centreline at its tip; ramp centred on it.
      float taper = headBase * (1.0 - map(pos.x, start_arrow, end_arrow, 0.0, 1.0));
      arrowCoverage = 1.0 - smoothstep(taper - smoothing / 2.0, taper + smoothing / 2.0, abs(pos.y));
      if (linkCoverage != arrowCoverage) {
        linkCoverage = max(linkCoverage, arrowCoverage);
      }
    }
    coverage = linkCoverage;
  } else coverage = smoothstep(0.5, 0.5 - smoothing, abs(pos.y));

  // Dashed / dotted stroke patterns. Applied to the visible pass only (renderMode == 0.0)
  // so that gaps stay fully pickable in the index pass. The arrowhead region is left solid.
  if (renderMode < 0.5 && (vLinkStyle == LINK_STYLE_DASHED || vLinkStyle == LINK_STYLE_DOTTED)) {
    bool inArrowHead = (useArrow > 0.5) && (pos.x > start_arrow) && (pos.x < end_arrow);
    if (!inArrowHead) {
      // Distance along the link in the dash pattern's space (screen px or world units; see the vertex shader).
      // fwidth() gives the screen-space rate of change, so the ramp is EDGE_RAMP_PX device pixels in either space.
      float phase = clamp(pos.x, 0.0, 1.0) * vLinkDashSpan;
      if (vLinkStyle == LINK_STYLE_DASHED) {
        float period = max(linkDashLength + linkDashGap, 0.001);
        // Half a ramp in the pattern's units: fwidth(phase) is the change in phase per device pixel.
        float aa = max(fwidth(phase), 1e-4) * (EDGE_RAMP_PX * 0.5);
        coverage *= strokeMask(phase, linkDashLength, period, aa);
      } else {
        // Dotted: round dots sized to the stroke width, spaced by diameter + gap.
        // On arrowed links the quad is widened to fit the arrowhead and the stroke
        // occupies only (1 - arrowWidthFactor) of it — size dots to the stroke,
        // not the widened quad. The quad also carries the ramp: (1 - smoothing) is the stroke's share.
        float diameter = (useArrow > 0.5 ? vLinkDashWidth * (1.0 - arrowWidthFactor) : vLinkDashWidth) * (1.0 - smoothing);
        if (linkBlending < 0.5) {
          // Unblended keeps only pixels whose centre is inside the dot. A dot under √2 device
          // px can miss every pixel centre and vanish; at √2 it always holds one. Pattern units
          // per device pixel from the phase's gradient (the pattern space is isotropic).
          float pxInPattern = max(length(vec2(dFdx(phase), dFdy(phase))), 1e-4);
          diameter = max(diameter, 1.4142136 * pxInPattern);
        }
        float period = max(diameter + linkDashGap, 0.001);
        float localX = mod(phase, period) - period * 0.5;
        float localY = pos.y * vLinkDashWidth;
        float r = length(vec2(localX, localY));
        // Half a ramp in the pattern's units: fwidth(r) is the change in r per device pixel.
        float aa = max(fwidth(r), 1e-4) * (EDGE_RAMP_PX * 0.5);
        coverage *= 1.0 - smoothstep(diameter * 0.5 - aa, diameter * 0.5 + aa, r);
      }
    }
  }

  float opacity = rgbaColor.a * coverage;

  // Apply hover color if this is the hovered link and hover color is defined.
  // Done last — after the gradient and the dash mask — so hover wins over every
  // color source (per-link color from the vertex stage and the endpoint gradient
  // alike), while the dash pattern and AA stay intact in the hover color.
  if (hoveredLinkIndex == linkIndex && hoveredLinkColor.a > -0.5) {
    color = hoveredLinkColor.rgb;
    opacity *= hoveredLinkColor.a;
  }

  if (renderMode > 2.5) {
    if (coverage < 0.5 || rgbaColor.a <= 0.0) discard;
    fragColor = vec4(encodePickingColor(linkIndex + pickingIndexOffset), pickingAlpha);
  } else if (renderMode > 0.0) {
    if (opacity <= 0.0) discard;
    fragColor = vec4(linkIndex, 0.0, 0.0, 1.0);
  } else if (linkBlending < 0.5) {
    // Unblended: opaque, hard edges. Soft fringes would write full RGB with partial
    // alpha; canvas compositing treats that as premultiplied and the edge reads
    // brighter than the solid core. Every fade is centred on its geometric edge, so
    // coverage 0.5 is that edge: keep the pixels whose centre is inside the stroke.
    // The vertex stage keeps unblended strokes at least a device pixel wide.
    if (coverage < 0.5 || opacity <= 0.0) discard;
    fragColor = vec4(color, 1.0);
  } else {
    fragColor = vec4(color, opacity);
  }

}
`, Ii = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec2 position, pointA, pointB;
in vec4 sourceColor;
in vec4 targetColor;
in float sourceWidth;
in float targetWidth;
in float arrow;
in float linkIndices;
in float linkStyle;

uniform sampler2D positionsTexture;
uniform sampler2D linkStatus;
uniform sampler2D exitTexture;
uniform sampler2D pointColorsTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform drawLineUniforms {
  mat4 transformationMatrix;
  float widthScale;
  float linkArrowsSizeScale;
  float spaceSize;
  vec2 screenSize;
  vec2 linkVisibilityDistanceRange;
  float linkVisibilityMinTransparency;
  float linkOpacity;
  float greyoutOpacity;
  float curvedWeight;
  float curvedLinkControlPointDistance;
  float curvedLinkSegments;
  float scaleLinksOnZoom;
  float maxPointSize;
  float renderMode;
  float hoveredLinkIndex;
  float hoveredLinkWidthIncrease;
  float isLinkHighlightingActive;
  float linkStatusTextureSize;
  float focusedLinkIndex;
  float focusedLinkWidthIncrease;
  float transitionProgress;
  float animateColors;
  float animateWidths;
  float animatePositions;
  vec4 pointDefaultColor;
  float linkColorInterpolateFromEndpoints;
  float linkBlending;
  float pixelRatio;
} drawLine;

#define transformationMatrix drawLine.transformationMatrix
#define widthScale drawLine.widthScale
#define linkArrowsSizeScale drawLine.linkArrowsSizeScale
#define spaceSize drawLine.spaceSize
#define screenSize drawLine.screenSize
#define linkVisibilityDistanceRange drawLine.linkVisibilityDistanceRange
#define linkVisibilityMinTransparency drawLine.linkVisibilityMinTransparency
#define linkOpacity drawLine.linkOpacity
#define greyoutOpacity drawLine.greyoutOpacity
#define curvedWeight drawLine.curvedWeight
#define curvedLinkControlPointDistance drawLine.curvedLinkControlPointDistance
#define curvedLinkSegments drawLine.curvedLinkSegments
#define scaleLinksOnZoom drawLine.scaleLinksOnZoom
#define maxPointSize drawLine.maxPointSize
#define renderMode drawLine.renderMode
#define hoveredLinkIndex drawLine.hoveredLinkIndex
#define hoveredLinkWidthIncrease drawLine.hoveredLinkWidthIncrease
#define isLinkHighlightingActive drawLine.isLinkHighlightingActive
#define linkStatusTextureSize drawLine.linkStatusTextureSize
#define focusedLinkIndex drawLine.focusedLinkIndex
#define focusedLinkWidthIncrease drawLine.focusedLinkWidthIncrease
#define transitionProgress drawLine.transitionProgress
#define animateColors drawLine.animateColors
#define animateWidths drawLine.animateWidths
#define animatePositions drawLine.animatePositions
#define pointDefaultColor drawLine.pointDefaultColor
#define linkColorInterpolateFromEndpoints drawLine.linkColorInterpolateFromEndpoints
#define linkBlending drawLine.linkBlending
#define pixelRatio drawLine.pixelRatio
#else
uniform mat3 transformationMatrix;
uniform float widthScale;
uniform float linkArrowsSizeScale;
uniform float spaceSize;
uniform vec2 screenSize;
uniform vec2 linkVisibilityDistanceRange;
uniform float linkVisibilityMinTransparency;
uniform float linkOpacity;
uniform float greyoutOpacity;
uniform float curvedWeight;
uniform float curvedLinkControlPointDistance;
uniform float curvedLinkSegments;
uniform bool scaleLinksOnZoom;
uniform float maxPointSize;
// renderMode: 0.0 = normal rendering, 1.0 = index buffer rendering for picking
uniform float renderMode;
uniform float hoveredLinkIndex;
uniform float hoveredLinkWidthIncrease;
uniform float isLinkHighlightingActive;
uniform float linkStatusTextureSize;
uniform float focusedLinkIndex;
uniform float focusedLinkWidthIncrease;
uniform float transitionProgress;
uniform float animateColors;
uniform float animateWidths;
uniform float animatePositions;
uniform vec4 pointDefaultColor;
uniform float linkColorInterpolateFromEndpoints;
uniform float linkBlending;
uniform float pixelRatio;
#endif

out vec4 rgbaColor;
out vec2 pos;
out float arrowLength;
out float useArrow;
out float smoothing;
out float arrowWidthFactor;
out float linkIndex;
// Per-instance constants (no per-vertex variation), so \`flat\` skips interpolation.
flat out float vLinkStyle;
flat out float vLinkDashSpan;
flat out float vLinkDashWidth;
flat out vec4 vEndpointColorA;
flat out vec4 vEndpointColorB;

float map(float value, float min1, float max1, float min2, float max2) {
  return min2 + (value - min1) * (max2 - min2) / (max1 - min1);
}

// Resolves NaN color channels the way the point draw shader does: NaN means "use the
// default" — the config default, blended toward the exit default as the endpoint fades
// out. Mirrors resolveColor in draw-points.vert.
vec4 resolveColor(vec4 color, float exitRamp) {
  vec4 defaultColor = mix(pointDefaultColor, vec4(EXIT_DEFAULT_COLOR_CHANNEL), exitRamp);
  return mix(color, defaultColor, isnan(color));
}

float calculateLinkWidth(float width) {
  float linkWidth;
  if (scaleLinksOnZoom > 0.0) {
    // Use original width if links should scale with zoom
    linkWidth = width;
  } else {
    // Adjust width based on zoom level to maintain visual size
    linkWidth = width / transformationMatrix[0][0];
    // Apply a non-linear scaling to avoid extreme widths
    linkWidth *= min(5.0, max(1.0, transformationMatrix[0][0] * 0.01));
  }
  // Limit link width based on whether it has an arrow
  if (useArrow > 0.5) {
    return min(linkWidth, (maxPointSize * 2.0) / transformationMatrix[0][0]);
  } else {
    return min(linkWidth, maxPointSize / transformationMatrix[0][0]);
  }
}

float calculateArrowWidth(float arrowWidth) {
  if (scaleLinksOnZoom > 0.0) {
    return arrowWidth;
  } else {
    // Apply the same scaling logic as calculateLinkWidth to maintain proportionality
    arrowWidth = arrowWidth / transformationMatrix[0][0];
    // Apply the same non-linear scaling to avoid extreme widths
    arrowWidth *= min(5.0, max(1.0, transformationMatrix[0][0] * 0.01));
    return arrowWidth;
  }
}

#ifdef SPACE_3D
// 3D variants work in pixels throughout (the quad is extruded in screen space after
// projection), unlike the 2D functions above which return space units. \`pxPerUnit\`
// is the perspective-attenuated zoom factor at the vertex's depth.
float calculateLinkWidth3D(float width, float pxPerUnit) {
  float linkWidth;
  if (scaleLinksOnZoom > 0.0) {
    linkWidth = width * pxPerUnit;
  } else {
    linkWidth = width * min(5.0, max(1.0, pxPerUnit * 0.01));
  }
  // Limit link width based on whether it has an arrow
  if (useArrow > 0.5) {
    return min(linkWidth, maxPointSize * 2.0);
  } else {
    return min(linkWidth, maxPointSize);
  }
}

float calculateArrowWidth3D(float arrowWidth, float pxPerUnit) {
  if (scaleLinksOnZoom > 0.0) {
    return arrowWidth * pxPerUnit;
  } else {
    return arrowWidth * min(5.0, max(1.0, pxPerUnit * 0.01));
  }
}
#endif

void main() {
  pos = position;
  linkIndex = linkIndices;
  vLinkStyle = linkStyle;

  ivec2 pointTexelA = ivec2(pointA);
  ivec2 pointTexelB = ivec2(pointB);

  vec4 pointPositionA = texelFetch(positionsTexture, pointTexelA, 0);
  vec4 pointPositionB = texelFetch(positionsTexture, pointTexelB, 0);

  // Skip links touching an absent (NaN position) point — interpolating from a NaN
  // endpoint would produce garbage geometry. Collapse the link off-screen. This only
  // catches snap removals: an animated removal freezes the endpoint at its last real
  // position, so absence must be read from the exit texture below. Checked before the
  // 2D/3D split (alpha carries z in 3D) so both projections are guarded.
  if (isnan(pointPositionA.x) || isnan(pointPositionA.y) || isnan(pointPositionA.a) ||
      isnan(pointPositionB.x) || isnan(pointPositionB.y) || isnan(pointPositionB.a)) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }

  // Exit status of both endpoints (R = previous absence, G = current absence). A link
  // is only as present as its endpoints.
  vec4 exitStatusA = texelFetch(exitTexture, pointTexelA, 0);
  vec4 exitStatusB = texelFetch(exitTexture, pointTexelB, 0);

  // Picking must not report a link to a removed point even mid-fade — same rule as
  // point picking, which excludes on current absence.
  if (renderMode > 0.0 && (exitStatusA.g > 0.5 || exitStatusB.g > 0.5)) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }

  // Visible pass: fade the link with the same animated exit ramp the point fade uses
  // (blend R→G during a position transition, settled G otherwise), so a removed
  // point's links fade out in sync with it instead of dangling at full opacity.
  float exitA = animatePositions > 0.0 ? mix(exitStatusA.r, exitStatusA.g, transitionProgress) : exitStatusA.g;
  float exitB = animatePositions > 0.0 ? mix(exitStatusB.r, exitStatusB.g, transitionProgress) : exitStatusB.g;
  float exitPresence = (1.0 - exitA) * (1.0 - exitB);
  if (exitPresence <= 0.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }

  // Sample the source/target point colors so the fragment shader can build a gradient
  // along the link. Skipped entirely when the gradient is off — the fragment shader
  // only reads these varyings inside its own gradient branch, keyed on the same flag.
  // The texture mirrors GraphData.pointColors, so channels may be NaN ("use the
  // default") — resolve them with the endpoint's exit ramp, like the point draw.
  // Assigned before the 2D/3D split so both paths write the varyings.
  if (linkColorInterpolateFromEndpoints > 0.5) {
    vEndpointColorA = resolveColor(texelFetch(pointColorsTexture, pointTexelA, 0), exitA);
    vEndpointColorB = resolveColor(texelFetch(pointColorsTexture, pointTexelB, 0), exitB);
  }

  // Dash/dot pattern geometry, filled per-branch below. \`dashSpan\` is the link length in
  // the pattern's space (screen px when scaleLinksOnZoom is off, else world units);
  // \`dashWidthScale\` converts that branch's native linkWidthPx into the same space.
  float dashSpan = 0.0;
  float dashWidthScale = 1.0;

  #ifdef SPACE_3D
  // 3D mode: project both endpoints (z lives in the position texture's alpha channel)
  // and extrude the quad in screen space after projection. Curved links are rational
  // Bezier curves evaluated in world space, bent within the plane facing the camera so
  // they read as curved from any orbit angle; with curvature off (a single segment) or
  // a zero control-point distance the link stays a straight clip-space segment.
  vec3 a3 = vec3(pointPositionA.rg, pointPositionA.a);
  vec3 b3 = vec3(pointPositionB.rg, pointPositionB.a);
  vec4 clipA = transformationMatrix * vec4(a3, 1.0);
  vec4 clipB = transformationMatrix * vec4(b3, 1.0);
  bool isCurved = curvedLinkSegments > 1.0 && curvedLinkControlPointDistance != 0.0;

  vec3 controlPoint3 = (a3 + b3) * 0.5;
  // Clip w is affine in world position and the curve stays inside the convex hull of
  // {a, b, control point} (given a non-negative curve weight), so the minimum over
  // those three bounds w along the whole curve. Straight links only need the endpoints.
  float minW = min(clipA.w, clipB.w);
  if (isCurved) {
    vec3 dirLink = b3 - a3;
    // Bend within the camera-facing plane; fall back to world-up (then world-x) when
    // the link is (nearly) parallel to the view direction.
    vec3 bend = cross(cameraForward(transformationMatrix), dirLink);
    if (dot(bend, bend) < 1e-6) bend = cross(dirLink, vec3(0.0, 1.0, 0.0));
    if (dot(bend, bend) < 1e-6) bend = vec3(1.0, 0.0, 0.0);
    controlPoint3 += normalize(bend) * length(dirLink) * curvedLinkControlPointDistance;
    minW = min(minW, (transformationMatrix * vec4(controlPoint3, 1.0)).w);
  }
  if (minW <= 0.0) {
    // Some part of the link can reach behind the camera — cull the whole link.
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    rgbaColor = vec4(0.0);
    arrowLength = 0.0;
    useArrow = 0.0;
    smoothing = 0.0;
    arrowWidthFactor = 0.0;
    return;
  }
  vec2 screenA = (clipA.xy / clipA.w) * 0.5 * screenSize;
  vec2 screenB = (clipB.xy / clipB.w) * 0.5 * screenSize;
  vec2 segPx = screenB - screenA;
  // Projected chord length in pixels — drives the visibility fade and the arrow
  // proportions for curved links too, matching 2D (which also uses the chord).
  float linkDistPx = length(segPx);

  // Centerline point for this vertex and the screen-space tangent to extrude along.
  vec4 clipCurr;
  vec2 tangentPx;
  if (isCurved) {
    float tCurr = position.x;
    float tPrev = max(0.0, tCurr - 1.0 / curvedLinkSegments);
    float tNext = min(1.0, tCurr + 1.0 / curvedLinkSegments);
    clipCurr = transformationMatrix * vec4(conicParametricCurve(a3, b3, controlPoint3, tCurr, curvedWeight), 1.0);
    vec4 clipPrev = transformationMatrix * vec4(conicParametricCurve(a3, b3, controlPoint3, tPrev, curvedWeight), 1.0);
    vec4 clipNext = transformationMatrix * vec4(conicParametricCurve(a3, b3, controlPoint3, tNext, curvedWeight), 1.0);
    // Every curve sample has w > 0 (guarded above), so the divides are safe.
    tangentPx = (clipNext.xy / clipNext.w - clipPrev.xy / clipPrev.w) * 0.5 * screenSize;
  } else {
    // Straight segment: interpolate in clip space (projectively correct for straight lines).
    clipCurr = mix(clipA, clipB, position.x);
    tangentPx = segPx;
  }
  // Pixels per space unit at this vertex's depth — gives a natural perspective
  // taper along the link when widths scale with zoom.
  float pxPerUnit = pxPerSpaceUnit(transformationMatrix, screenSize, clipCurr.w);

  // Dash pattern space in 3D. Screen mode uses the projected chord length in px;
  // world mode uses the straight-line world length. linkWidthPx (below) is in px,
  // so world mode divides it back into world units to match dashSpan.
  float worldLen3D = length(b3 - a3);
  dashSpan = scaleLinksOnZoom > 0.0 ? worldLen3D : linkDistPx;
  dashWidthScale = scaleLinksOnZoom > 0.0 ? (pxPerUnit > 0.0 ? 1.0 / pxPerUnit : 0.0) : 1.0;
  #else
  vec2 a = pointPositionA.xy;
  vec2 b = pointPositionB.xy;

  // Calculate direction vector and its perpendicular
  vec2 xBasis = b - a;
  vec2 yBasis = normalize(vec2(-xBasis.y, xBasis.x));

  // Calculate link distance and control point for curved link
  float linkDist = length(xBasis);
  float h = curvedLinkControlPointDistance;
  vec2 controlPoint = (a + b) / 2.0 + yBasis * linkDist * h;

  // Convert link distance to screen pixels
  float linkDistPx = linkDist * transformationMatrix[0][0];

  // Dash pattern space in 2D. Screen mode measures in screen px (linkDist * zoom == linkDistPx);
  // world mode measures in world units. linkWidthPx (below) is in world units here, so the same
  // scale converts it into the pattern's space.
  dashWidthScale = scaleLinksOnZoom > 0.0 ? 1.0 : transformationMatrix[0][0];
  dashSpan = linkDist * dashWidthScale;
  #endif

  float lineWidthBase = animateWidths > 0.0
    ? mix(sourceWidth, targetWidth, transitionProgress)
    : targetWidth;
  vec4 lineColor = animateColors > 0.0
    ? mix(sourceColor, targetColor, transitionProgress)
    : targetColor;
  
  // Calculate line width using the width scale
  float linkWidth = lineWidthBase * widthScale;
  // A width of 0 draws nothing, as a point of size 0 does: culled here, before the hover and
  // focus increases and the one-pixel floor could widen an absent link. Not pickable either.
  if (linkWidth <= 0.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }
  float k = 2.0;
  // Arrow width is proportionally larger than the line width
  float arrowWidth = linkWidth * k;
  arrowWidth *= linkArrowsSizeScale;

  // Ensure arrow width difference is non-negative to prevent unwanted changes to link width
  float arrowWidthDifference = max(0.0, arrowWidth - linkWidth);

  // Calculate arrow width in pixels
  // Calculate arrow length proportional to its width
  // 0.866 is approximately sqrt(3)/2 - related to equilateral triangle geometry
  // Cap the length to avoid overly long arrows on short links
  #ifdef SPACE_3D
  float arrowWidthPx = calculateArrowWidth3D(arrowWidth, pxPerUnit);
  arrowLength = min(0.3, (0.866 * arrowWidthPx * 2.0) / max(linkDistPx, 1e-6));
  #else
  float arrowWidthPx = calculateArrowWidth(arrowWidth);
  arrowLength = min(0.3, (0.866 * arrowWidthPx * 2.0) / linkDist);
  #endif

  useArrow = arrow;
  if (useArrow > 0.5) {
    linkWidth += arrowWidthDifference;
  }

  arrowWidthFactor = arrowWidthDifference / linkWidth;

  // Calculate final link width with smoothing.
  // In 3D everything below is in pixels; in 2D it is in space units (px / zoom factor).
  // Center a one-ramp-wide fade on each stroke edge.
  // Strokes thinner than the ramp use the ramp width with reduced alpha.
  // Unblended strokes cannot be dimmed: the fragment cuts them at the edge instead, and a
  // stroke under a device pixel is drawn one pixel wide (its body, when it has an arrowhead).
  // Units: EDGE_RAMP_PX is device px; / pixelRatio → CSS px, where 3D widths live; / k → world for 2D,
  // k = transformationMatrix[0][0] (the matrix carries no DPR). Widths are extruded in screen (3D) or
  // world (2D) space, so unlike gl_PointSize they never multiply by pixelRatio. The *Px values below
  // are CSS px in 3D and world units in 2D.
  float thinAlpha = 1.0;
  float bodyShare = useArrow > 0.5 ? 1.0 - arrowWidthFactor : 1.0;
  #ifdef SPACE_3D
  float linkWidthPx = calculateLinkWidth3D(linkWidth, pxPerUnit);

  if (renderMode > 0.0) {
    // Add 5 pixels padding for better hover detection
    linkWidthPx += 5.0;
  }
  // Match the visible-pass width increases so the pickable area covers the full rendered link
  if (hoveredLinkIndex == linkIndex) {
    linkWidthPx += hoveredLinkWidthIncrease;
  }
  if (focusedLinkIndex == linkIndex) {
    linkWidthPx += focusedLinkWidthIncrease;
  }
  float smoothingPx = EDGE_RAMP_PX / pixelRatio;
  thinAlpha = min(linkWidthPx / smoothingPx, 1.0);
  float minWidthPx = smoothingPx;
  if (linkBlending < 0.5) {
    thinAlpha = 1.0;
    // One device px, the same chain as the ramp.
    minWidthPx = (1.0 / pixelRatio) / bodyShare;
  }
  linkWidthPx = max(linkWidthPx, minWidthPx) + smoothingPx;
  smoothing = smoothingPx / linkWidthPx;
  #else
  float linkWidthPx = calculateLinkWidth(linkWidth);

  if (renderMode > 0.0) {
    // Add 5 pixels padding for better hover detection
    linkWidthPx += 5.0 / transformationMatrix[0][0];
    // Match the visible-pass width increases so the pickable area covers the full rendered link
    if (hoveredLinkIndex == linkIndex) {
      linkWidthPx += hoveredLinkWidthIncrease / transformationMatrix[0][0];
    }
    if (focusedLinkIndex == linkIndex) {
      linkWidthPx += focusedLinkWidthIncrease / transformationMatrix[0][0];
    }
  } else {
    // Add pixel increase if this is the hovered link
    if (hoveredLinkIndex == linkIndex) {
      linkWidthPx += hoveredLinkWidthIncrease / transformationMatrix[0][0];
    }
    // Add pixel increase if this is the focused link
    if (focusedLinkIndex == linkIndex) {
      linkWidthPx += focusedLinkWidthIncrease / transformationMatrix[0][0];
    }
  }
  float smoothingPx = (EDGE_RAMP_PX / pixelRatio) / transformationMatrix[0][0];
  thinAlpha = min(linkWidthPx / smoothingPx, 1.0);
  float minWidthPx = smoothingPx;
  if (linkBlending < 0.5) {
    thinAlpha = 1.0;
    // One device px → world, the same chain as the ramp.
    minWidthPx = (1.0 / pixelRatio) / transformationMatrix[0][0] / bodyShare;
  }
  linkWidthPx = max(linkWidthPx, minWidthPx) + smoothingPx;
  smoothing = smoothingPx / linkWidthPx;
  #endif

  // Publish the dash pattern span and the link thickness in the pattern's space so the
  // fragment shader can draw dashes/dots (the dot diameter is the quad less its ramp).
  // Both are in the same units (screen px or world), keeping dots round in either mode.
  vLinkDashSpan = dashSpan;
  vLinkDashWidth = linkWidthPx * dashWidthScale;

  // Calculate final color with opacity based on link distance
  vec3 rgbColor = lineColor.rgb;
  // Fade long links toward the minimum transparency, saturating at 1 so links
  // shorter than the range minimum never exceed the configured opacity. A
  // degenerate (or inverted) range acts as a hard threshold instead of
  // dividing by zero in map().
  float visibilityFade = linkVisibilityDistanceRange.g > linkVisibilityDistanceRange.r
    ? map(linkDistPx, linkVisibilityDistanceRange.g, linkVisibilityDistanceRange.r, 0.0, 1.0)
    : (linkDistPx <= linkVisibilityDistanceRange.g ? 1.0 : 0.0);
  float opacity = lineColor.a * linkOpacity * clamp(visibilityFade, linkVisibilityMinTransparency, 1.0);
  // Fade with the exit ramp of the endpoints (1 = both fully present).
  opacity *= exitPresence;
  // A stroke drawn at ramp width: alpha scales it back to its true width.
  opacity *= thinAlpha;

  // Apply greyed-out status from the link status texture. Blended rendering dims
  // greyed links by greyoutOpacity. Unblended rendering hides them instead: alpha is
  // ignored at write time, links render opaque and can only overwrite each other, so a
  // dimmed link drawn later would cut into highlighted links; collapsing the instance
  // also skips its fill cost. Runs in the picking pass too — a hidden link is not
  // hoverable, matching what is on screen.
  if (isLinkHighlightingActive > 0.0 && linkStatusTextureSize > 0.0) {
    int statusTexSize = int(linkStatusTextureSize);
    int statusIndex = int(linkIndices);
    ivec2 statusTexel = ivec2(statusIndex % statusTexSize, statusIndex / statusTexSize);
    vec4 linkStatusValue = texelFetch(linkStatus, statusTexel, 0);
    if (linkStatusValue.r > 0.0) {
      if (linkBlending < 0.5) {
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        return;
      }
      opacity *= greyoutOpacity;
    }
  }

  // Pass final color to fragment shader. Hover color is applied in the fragment
  // shader, after the endpoint gradient, so it wins for gradient links too.
  rgbaColor = vec4(rgbColor, opacity);

  #ifdef SPACE_3D
  // Offset the centerline point along the screen-space perpendicular of its tangent.
  // The offset is pre-multiplied by w so it survives the perspective divide.
  vec2 normalPx = dot(tangentPx, tangentPx) > 0.0 ? normalize(vec2(-tangentPx.y, tangentPx.x)) : vec2(0.0, 1.0);
  clipCurr.xy += normalPx * (linkWidthPx * position.y) * (2.0 / screenSize) * clipCurr.w;
  gl_Position = clipCurr;
  #else
  // Calculate position on the curved path
  float t = position.x;
  float w = curvedWeight;

  float tPrev = t - 1.0 / curvedLinkSegments;
  float tNext = t + 1.0 / curvedLinkSegments;

  vec2 pointCurr = conicParametricCurve(a, b, controlPoint, t, w);

  vec2 pointPrev = conicParametricCurve(a, b, controlPoint, max(0.0, tPrev), w);
  vec2 pointNext = conicParametricCurve(a, b, controlPoint, min(tNext, 1.0), w);

  vec2 xBasisCurved = pointNext - pointPrev;
  vec2 yBasisCurved = normalize(vec2(-xBasisCurved.y, xBasisCurved.x));

  pointCurr += yBasisCurved * linkWidthPx * position.y;

  // Transform to clip space coordinates
  vec2 p = 2.0 * pointCurr / spaceSize - 1.0;
  p *= spaceSize / screenSize;

  #ifdef USE_UNIFORM_BUFFERS
  mat3 transformMat3 = mat3(transformationMatrix);
  vec3 final = transformMat3 * vec3(p, 1);
  #else
  vec3 final = transformationMatrix * vec3(p, 1);
  #endif

  gl_Position = vec4(final.rg, 0, 1);
  #endif
}`, Ri = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec4 rgba;

out vec4 fragColor;

void main() {
  fragColor = rgba;
}
`, Ai = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec2 pointA;
in vec2 pointB;
in float linkIndices;

uniform sampler2D positionsTexture;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform fillSampledLinksUniforms {
  mat4 transformationMatrix;
  float spaceSize;
  vec2 screenSize;
  float curvedWeight;
  float curvedLinkControlPointDistance;
  float curvedLinkSegments;
} fillSampledLinks;

#define transformationMatrix fillSampledLinks.transformationMatrix
#define spaceSize fillSampledLinks.spaceSize
#define screenSize fillSampledLinks.screenSize
#define curvedWeight fillSampledLinks.curvedWeight
#define curvedLinkControlPointDistance fillSampledLinks.curvedLinkControlPointDistance
#define curvedLinkSegments fillSampledLinks.curvedLinkSegments
#else
uniform float spaceSize;
uniform vec2 screenSize;
uniform float curvedWeight;
uniform float curvedLinkControlPointDistance;
uniform float curvedLinkSegments;
uniform mat3 transformationMatrix;
#endif

out vec4 rgba;

void main() {
  ivec2 pointTexelA = ivec2(pointA);
  ivec2 pointTexelB = ivec2(pointB);

  // Skip a link touching an absent (faded-out) point. exit.G = current absence.
  if (texelFetch(exitTexture, pointTexelA, 0).g > 0.5 ||
      texelFetch(exitTexture, pointTexelB, 0).g > 0.5) {
    rgba = vec4(0.0);
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  vec4 posA = texelFetch(positionsTexture, pointTexelA, 0);
  vec4 posB = texelFetch(positionsTexture, pointTexelB, 0);

  #ifdef SPACE_3D
  // 3D mode: project both endpoints (z in the texture's alpha channel), compute the
  // label angle from the projected screen tangent, and place the sample at the
  // projected chord midpoint (even when links render curved — the curve's midpoint
  // tangent is chord-parallel anyway). Midpoint z is recovered on the CPU.
  vec4 clipA = transformationMatrix * vec4(posA.rg, posA.a, 1.0);
  vec4 clipB = transformationMatrix * vec4(posB.rg, posB.a, 1.0);
  vec3 mid3 = (vec3(posA.rg, posA.a) + vec3(posB.rg, posB.a)) * 0.5;
  vec4 clipMid = transformationMatrix * vec4(mid3, 1.0);
  if (clipA.w <= 0.0 || clipB.w <= 0.0 || clipMid.w <= 0.0) {
    // Either endpoint behind the camera — keep the vertex off the sampling grid.
    rgba = vec4(-1.0);
    gl_Position = vec4(2.0, 2.0, 0.0, 1.0);
    gl_PointSize = 1.0;
    return;
  }
  vec2 screenA = (clipA.xy / clipA.w + 1.0) * screenSize / 2.0;
  vec2 screenB = (clipB.xy / clipB.w + 1.0) * screenSize / 2.0;
  vec2 tangent = screenB - screenA;
  float angle = -atan(tangent.y, tangent.x);
  vec2 mid = mid3.xy;
  vec2 pointScreenPosition = (clipMid.xy / clipMid.w + 1.0) * screenSize / 2.0;
  #else
  vec2 a = posA.rg;
  vec2 b = posB.rg;

  vec2 tangent = b - a;
  float angle = -atan(tangent.y, tangent.x);

  vec2 mid;
  if (curvedLinkSegments <= 1.0) {
    mid = (a + b) * 0.5;
  } else if (curvedLinkControlPointDistance != 0.0 && curvedWeight != 0.0) {
    vec2 xBasis = b - a;
    vec2 yBasis = normalize(vec2(-xBasis.y, xBasis.x));
    float linkDist = length(xBasis);
    float h = curvedLinkControlPointDistance;
    vec2 controlPoint = (a + b) / 2.0 + yBasis * linkDist * h;
    mid = conicParametricCurve(a, b, controlPoint, 0.5, curvedWeight);
  } else {
    mid = (a + b) * 0.5;
  }

  vec2 p = 2.0 * mid / spaceSize - 1.0;
  p *= spaceSize / screenSize;
  #ifdef USE_UNIFORM_BUFFERS
  mat3 transformMat3 = mat3(transformationMatrix);
  vec3 final = transformMat3 * vec3(p, 1);
  #else
  vec3 final = transformationMatrix * vec3(p, 1);
  #endif

  vec2 pointScreenPosition = (final.xy + 1.0) * screenSize / 2.0;
  #endif

  rgba = vec4(linkIndices, mid.x, mid.y, angle);
  float i = (pointScreenPosition.x + 0.5) / screenSize.x;
  float j = (pointScreenPosition.y + 0.5) / screenSize.y;
  gl_Position = vec4(2.0 * vec2(i, j) - 1.0, 0.0, 1.0);

  gl_PointSize = 1.0;
}
`;
function st(h) {
  const e = h[0];
  return h[3] > 0 && e >= 0 ? e : void 0;
}
class ae {
  constructor(e, t) {
    this.buffer = null, this.sync = null, this.isInFlight = !1, this.gl = e, this.data = new Float32Array(t);
  }
  get inFlight() {
    return this.isInFlight;
  }
  /** Whether the GPU has yet to reach the copy. Unlike `poll()`, it leaves the result to be collected. */
  get isPending() {
    return !this.isInFlight || !this.sync ? !1 : this.gl.clientWaitSync(this.sync, 0, 0) === this.gl.TIMEOUT_EXPIRED;
  }
  /**
   * Starts an async read of an RGBA32F window from the framebuffer.
   * Returns `false` (and does nothing) while a previous read is still in flight.
   */
  issue(e, t, i, n, s) {
    if (this.isInFlight) return !1;
    const { gl: o } = this;
    if (n * s * 4 > this.data.length || (this.buffer || (this.buffer = o.createBuffer()), !this.buffer)) return !1;
    const r = o.getParameter(o.READ_FRAMEBUFFER_BINDING), a = o.getParameter(o.PIXEL_PACK_BUFFER_BINDING);
    return o.bindFramebuffer(o.READ_FRAMEBUFFER, e), o.bindBuffer(o.PIXEL_PACK_BUFFER, this.buffer), o.bufferData(o.PIXEL_PACK_BUFFER, this.data.byteLength, o.STREAM_READ), o.readPixels(t, i, n, s, o.RGBA, o.FLOAT, 0), o.bindBuffer(o.PIXEL_PACK_BUFFER, a), o.bindFramebuffer(o.READ_FRAMEBUFFER, r), this.sync = o.fenceSync(o.SYNC_GPU_COMMANDS_COMPLETE, 0), o.flush(), this.isInFlight = this.sync !== null, this.isInFlight;
  }
  /**
   * Polls the fence. Returns the window's pixels once the GPU has finished the
   * copy (the `getBufferSubData` is then guaranteed not to stall), or `null`
   * while the read is still pending or nothing is in flight.
   * The returned array is reused by subsequent reads — consume it immediately.
   */
  poll() {
    if (!this.isInFlight || !this.sync || !this.buffer) return null;
    const { gl: e } = this, t = e.clientWaitSync(this.sync, 0, 0);
    if (t === e.TIMEOUT_EXPIRED || (e.deleteSync(this.sync), this.sync = null, this.isInFlight = !1, t !== e.ALREADY_SIGNALED && t !== e.CONDITION_SATISFIED)) return null;
    const i = e.getParameter(e.PIXEL_PACK_BUFFER_BINDING);
    return e.bindBuffer(e.PIXEL_PACK_BUFFER, this.buffer), e.getBufferSubData(e.PIXEL_PACK_BUFFER, 0, this.data), e.bindBuffer(e.PIXEL_PACK_BUFFER, i), this.data;
  }
  /** Drops an in-flight read (e.g. when the buffer it targeted was recreated). */
  cancel() {
    this.sync && (this.gl.deleteSync(this.sync), this.sync = null), this.isInFlight = !1;
  }
  destroy() {
    this.cancel(), this.buffer && (this.gl.deleteBuffer(this.buffer), this.buffer = null);
  }
}
const Li = (h) => {
  const e = Jt().exponent(2).range([0, 1]).domain([-1, 1]), t = si(0, h).map((n) => -0.5 + n / h);
  t.push(0.5);
  const i = new Array(t.length * 2);
  return t.forEach((n, s) => {
    i[s * 2] = [e(n * 2), 0.5], i[s * 2 + 1] = [e(n * 2), -0.5];
  }), i;
};
function be(h) {
  const e = new Float32Array(h * h * 2);
  for (let t = 0; t < h; t++)
    for (let i = 0; i < h; i++) {
      const n = t * h * 2 + i * 2;
      e[n + 0] = i, e[n + 1] = t;
    }
  return e;
}
function Ge(h, e, t) {
  return !e || e.byteLength !== t.byteLength ? (e && !e.destroyed && e.destroy(), h.createBuffer({ data: t, usage: P.VERTEX | P.COPY_DST })) : (e.write(t), e);
}
function de(h, e, t, i, n, s) {
  const o = n ? n.length / s : 0, r = e.length / s;
  if (o === r && t && !t.destroyed && i && !i.destroyed) {
    const d = i, u = t;
    return u.write(e), {
      source: d,
      target: u,
      previous: new Float32Array(e),
      sourceData: n ?? e
    };
  }
  const l = new Float32Array(e.length), c = Math.min(o, r);
  for (let d = 0; d < c * s; d += 1)
    l[d] = (n == null ? void 0 : n[d]) ?? e[d] ?? 0;
  for (let d = c * s; d < e.length; d += 1)
    l[d] = e[d] ?? 0;
  return t && !t.destroyed && t.destroy(), i && !i.destroyed && i.destroy(), {
    source: h.createBuffer({
      data: l,
      usage: P.VERTEX | P.COPY_DST
    }),
    target: h.createBuffer({
      data: e,
      usage: P.VERTEX | P.COPY_DST
    }),
    previous: new Float32Array(e),
    sourceData: l
  };
}
function C(h, e) {
  const t = ii.getInfo(h);
  return e * (t.bytesPerPixel ?? 0);
}
function L(h, e) {
  return !h || h.length !== 2 ? e : [h[0], h[1]];
}
function B(h, e) {
  return !h || h.length !== 4 ? e : [h[0], h[1], h[2], h[3]];
}
const G = (h) => Number.isInteger(h) ? h.toFixed(1) : String(h);
class Bi extends Y {
  constructor() {
    super(...arguments), this.isLinkIndexBufferStale = !0, this.linkStatusTextureSize = 0, this.programsSpaceDimensions = 2, this.transitionProgress = 1, this.shouldAnimateLinkColors = !1, this.shouldAnimateLinkWidths = !1, this.shouldAnimatePositions = !1, this.isSamplingHiddenLinks = !1, this._linkStatusMask = new Ee();
  }
  /** Whether an async link-pick readback is awaiting its GPU fence (the render loop must keep polling). */
  get isPickInFlight() {
    var e;
    return ((e = this.pickingReadback) == null ? void 0 : e.inFlight) ?? !1;
  }
  /** Whether the GPU has yet to reach the link pick in flight. */
  get isPickReadbackPending() {
    var e;
    return ((e = this.pickingReadback) == null ? void 0 : e.isPending) ?? !1;
  }
  get isEnabled() {
    return this.config.renderLinks !== !1 || this.isSamplingHiddenLinks;
  }
  initPrograms() {
    if (!this.isEnabled) return;
    const { device: e, config: t, store: i, data: n } = this;
    this.programsSpaceDimensions !== i.spaceDimensions && (this.programsSpaceDimensions = i.spaceDimensions, this.drawCurveCommand && (this.drawCurveCommand.destroy(), this.drawCurveCommand = void 0), this.drawCurvePickingCommand && (this.drawCurvePickingCommand.destroy(), this.drawCurvePickingCommand = void 0), this.fillSampledLinksFboCommand && (this.fillSampledLinksFboCommand.destroy(), this.fillSampledLinksFboCommand = void 0)), this.updateLinkIndexFbo(), this.isLinkIndexBufferStale = !0, this.curveLineGeometry || this.updateCurveLineGeometry();
    const s = this.data.linksNumber ?? 0;
    this.pointABuffer || (this.pointABuffer = e.createBuffer({
      data: new Float32Array(s * 2),
      usage: P.VERTEX | P.COPY_DST
    })), this.pointBBuffer || (this.pointBBuffer = e.createBuffer({
      data: new Float32Array(s * 2),
      usage: P.VERTEX | P.COPY_DST
    })), this.arrowBuffer || (this.arrowBuffer = e.createBuffer({
      data: new Float32Array(s),
      usage: P.VERTEX | P.COPY_DST
    })), this.linkStyleBuffer || (this.linkStyleBuffer = e.createBuffer({
      data: new Float32Array(s),
      usage: P.VERTEX | P.COPY_DST
    })), this.linkIndexBuffer || (this.linkIndexBuffer = e.createBuffer({
      data: new Float32Array(s),
      usage: P.VERTEX | P.COPY_DST
    })), this.drawLineUniformStore || (this.drawLineUniformStore = new z(e, {
      drawLineUniforms: {
        uniformTypes: {
          transformationMatrix: "mat4x4<f32>",
          widthScale: "f32",
          linkArrowsSizeScale: "f32",
          spaceSize: "f32",
          screenSize: "vec2<f32>",
          linkVisibilityDistanceRange: "vec2<f32>",
          linkVisibilityMinTransparency: "f32",
          linkOpacity: "f32",
          greyoutOpacity: "f32",
          curvedWeight: "f32",
          curvedLinkControlPointDistance: "f32",
          curvedLinkSegments: "f32",
          scaleLinksOnZoom: "f32",
          maxPointSize: "f32",
          renderMode: "f32",
          hoveredLinkIndex: "f32",
          hoveredLinkWidthIncrease: "f32",
          isLinkHighlightingActive: "f32",
          linkStatusTextureSize: "f32",
          focusedLinkIndex: "f32",
          focusedLinkWidthIncrease: "f32",
          transitionProgress: "f32",
          animateColors: "f32",
          animateWidths: "f32",
          animatePositions: "f32",
          pointDefaultColor: "vec4<f32>",
          linkColorInterpolateFromEndpoints: "f32",
          linkBlending: "f32",
          pixelRatio: "f32"
        },
        defaultUniforms: {
          transformationMatrix: i.transformationMatrix4x4,
          widthScale: t.linkWidthScale,
          linkArrowsSizeScale: t.linkArrowsSizeScale,
          spaceSize: i.adjustedSpaceSize,
          screenSize: L(i.screenSize, [0, 0]),
          linkVisibilityDistanceRange: L(t.linkVisibilityDistanceRange, [0, 0]),
          linkVisibilityMinTransparency: t.linkVisibilityMinTransparency,
          linkOpacity: t.linkOpacity,
          greyoutOpacity: t.linkGreyoutOpacity,
          curvedWeight: t.curvedLinkWeight,
          curvedLinkControlPointDistance: t.curvedLinkControlPointDistance,
          curvedLinkSegments: t.curvedLinks ? t.curvedLinkSegments : 1,
          scaleLinksOnZoom: t.scaleLinksOnZoom ? 1 : 0,
          maxPointSize: i.maxPointSize,
          renderMode: 0,
          hoveredLinkIndex: i.hoveredLinkIndex ?? -1,
          hoveredLinkWidthIncrease: t.hoveredLinkWidthIncrease,
          isLinkHighlightingActive: 0,
          linkStatusTextureSize: 0,
          focusedLinkIndex: t.focusedLinkIndex ?? -1,
          focusedLinkWidthIncrease: t.focusedLinkWidthIncrease,
          transitionProgress: 1,
          animateColors: 0,
          animateWidths: 0,
          animatePositions: 0,
          pointDefaultColor: B(this.data.defaultRgba, [0, 0, 0, 1]),
          linkColorInterpolateFromEndpoints: t.linkColorInterpolateFromEndpoints ? 1 : 0,
          linkBlending: t.linkBlending ? 1 : 0,
          pixelRatio: t.pixelRatio
        }
      },
      drawLineFragmentUniforms: {
        uniformTypes: {
          renderMode: "f32",
          linkDashLength: "f32",
          linkDashGap: "f32",
          linkColorInterpolateFromEndpoints: "f32",
          hoveredLinkIndex: "f32",
          hoveredLinkColor: "vec4<f32>",
          linkBlending: "f32",
          pickingAlpha: "f32",
          pickingIndexOffset: "f32"
        },
        defaultUniforms: {
          pickingAlpha: 1,
          pickingIndexOffset: 0,
          renderMode: 0,
          linkDashLength: t.linkDashLength,
          linkDashGap: t.linkDashGap,
          linkColorInterpolateFromEndpoints: t.linkColorInterpolateFromEndpoints ? 1 : 0,
          hoveredLinkIndex: i.hoveredLinkIndex ?? -1,
          hoveredLinkColor: B(i.hoveredLinkColor, [-1, -1, -1, -1]),
          linkBlending: t.linkBlending ? 1 : 0
        }
      }
    })), this.drawCurveCommand || (this.drawCurveCommand = this.createDrawCurveCommand(this.getLinkBlendParameters(this.config.linkBlending))), this.isLinkBlendingActive = this.config.linkBlending, this.fillSampledLinksUniformStore || (this.fillSampledLinksUniformStore = new z(e, {
      fillSampledLinksUniforms: {
        uniformTypes: {
          transformationMatrix: "mat4x4<f32>",
          spaceSize: "f32",
          screenSize: "vec2<f32>",
          curvedWeight: "f32",
          curvedLinkControlPointDistance: "f32",
          curvedLinkSegments: "f32"
        },
        defaultUniforms: {
          transformationMatrix: i.transformationMatrix4x4,
          spaceSize: i.adjustedSpaceSize,
          screenSize: L(i.screenSize, [0, 0]),
          curvedWeight: t.curvedLinkWeight,
          curvedLinkControlPointDistance: t.curvedLinkControlPointDistance,
          curvedLinkSegments: t.curvedLinks ? t.curvedLinkSegments : 1
        }
      }
    })), this.fillSampledLinksFboCommand || (this.fillSampledLinksFboCommand = new D(e, {
      fs: Ri,
      vs: Ai,
      modules: [nt, Le],
      topology: "point-list",
      vertexCount: n.linksNumber ?? 0,
      attributes: {
        ...this.pointABuffer && { pointA: this.pointABuffer },
        ...this.pointBBuffer && { pointB: this.pointBBuffer },
        ...this.linkIndexBuffer && { linkIndices: this.linkIndexBuffer }
      },
      bufferLayout: [
        { name: "pointA", format: "float32x2" },
        { name: "pointB", format: "float32x2" },
        { name: "linkIndices", format: "float32" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...i.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        fillSampledLinksUniforms: this.fillSampledLinksUniformStore.getManagedUniformBuffer("fillSampledLinksUniforms")
      },
      parameters: {
        ...T,
        depthWriteEnabled: !1,
        depthCompare: "always",
        blend: !1
      }
    })), this.updateSampledLinksGrid(), this.updateLinkStatus();
  }
  drawPicking(e, t, i = 0) {
    this.draw(e, { alpha: t, indexOffset: i });
  }
  draw(e, t) {
    if (!this.isEnabled) return;
    const { config: i, points: n, store: s } = this;
    if (!n || !n.currentPositionTexture || n.currentPositionTexture.destroyed || (n.exitTexture || n.updateExit(), !n.exitTexture || n.exitTexture.destroyed) || ((!this.pointABuffer || !this.pointBBuffer) && this.updatePointsBuffer(), this.targetColorBuffer || this.updateColor(), this.targetWidthBuffer || this.updateWidth(), this.arrowBuffer || this.updateArrow(), this.linkStyleBuffer || this.updateStyle(), this.curveLineGeometry || this.updateCurveLineGeometry(), !this.drawCurveCommand || !this.drawLineUniformStore || !this.linkStatusTexture)) return;
    this.updateLinkBlending();
    const o = i.highlightedLinkIndices !== void 0;
    this.drawLineUniformStore.setUniforms({
      drawLineUniforms: {
        transformationMatrix: s.transformationMatrix4x4,
        widthScale: i.linkWidthScale,
        linkArrowsSizeScale: i.linkArrowsSizeScale,
        spaceSize: s.adjustedSpaceSize,
        screenSize: L(s.screenSize, [0, 0]),
        linkVisibilityDistanceRange: L(i.linkVisibilityDistanceRange, [0, 0]),
        linkVisibilityMinTransparency: i.linkVisibilityMinTransparency,
        linkOpacity: i.linkOpacity,
        greyoutOpacity: i.linkGreyoutOpacity,
        curvedWeight: i.curvedLinkWeight,
        curvedLinkControlPointDistance: i.curvedLinkControlPointDistance,
        curvedLinkSegments: i.curvedLinks ? i.curvedLinkSegments : 1,
        scaleLinksOnZoom: i.scaleLinksOnZoom ? 1 : 0,
        maxPointSize: s.maxPointSize,
        renderMode: t ? 3 : 0,
        hoveredLinkIndex: s.hostHoveredLinkIndex ?? s.hoveredLinkIndex ?? -1,
        hoveredLinkWidthIncrease: i.hoveredLinkWidthIncrease,
        isLinkHighlightingActive: o ? 1 : 0,
        linkStatusTextureSize: this.linkStatusTextureSize,
        focusedLinkIndex: i.focusedLinkIndex ?? -1,
        focusedLinkWidthIncrease: i.focusedLinkWidthIncrease,
        transitionProgress: this.transitionProgress,
        animateColors: this.shouldAnimateLinkColors ? 1 : 0,
        animateWidths: this.shouldAnimateLinkWidths ? 1 : 0,
        animatePositions: this.shouldAnimatePositions ? 1 : 0,
        // Read-time NaN resolution of endpoint colors needs the config default.
        // Cached parse — draw() runs per frame, so no color-string parsing here.
        pointDefaultColor: B(this.data.defaultRgba, [0, 0, 0, 1]),
        linkColorInterpolateFromEndpoints: i.linkColorInterpolateFromEndpoints ? 1 : 0,
        linkBlending: i.linkBlending ? 1 : 0,
        pixelRatio: i.pixelRatio
      },
      drawLineFragmentUniforms: {
        pickingAlpha: (t == null ? void 0 : t.alpha) ?? 1,
        pickingIndexOffset: (t == null ? void 0 : t.indexOffset) ?? 0,
        renderMode: t ? 3 : 0,
        linkDashLength: i.linkDashLength,
        linkDashGap: i.linkDashGap,
        linkColorInterpolateFromEndpoints: i.linkColorInterpolateFromEndpoints ? 1 : 0,
        hoveredLinkIndex: s.hostHoveredLinkIndex ?? s.hoveredLinkIndex ?? -1,
        hoveredLinkColor: B(s.hoveredLinkColor, [-1, -1, -1, -1]),
        linkBlending: i.linkBlending ? 1 : 0
      }
    }), this.drawCurveCommand.setBindings({
      positionsTexture: n.currentPositionTexture,
      exitTexture: n.exitTexture,
      linkStatus: this.linkStatusTexture,
      // Endpoint colors for gradient links. The sampler must always have a valid texture
      // bound, but the stand-in is never sampled: with the gradient off the vertex shader
      // skips the fetches, and with it on Points.updateColor() has built the real texture
      // (initial create runs it before the first draw; runtime toggles go through
      // updateStateFromConfig, which re-runs it on the flag change).
      pointColorsTexture: n.pointColorsTexture ?? n.currentPositionTexture
    }), this.drawCurveCommand.setInstanceCount(this.data.linksNumber ?? 0), t && this.drawCurveCommand.setParameters({ ...T, ...s.is3D ? { depthCompare: "less-equal", depthWriteEnabled: !0 } : {} });
    try {
      this.drawCurveCommand.draw(e);
    } finally {
      t && this.drawCurveCommand.setParameters(this.getLinkBlendParameters(i.linkBlending));
    }
  }
  updateLinkIndexFbo() {
    var r, a, l;
    if (!this.isEnabled) return;
    const { device: e, store: t } = this;
    if (!this.store.isLinkHoveringEnabled) return;
    const i = t.screenSize ?? [0, 0], n = i[0], s = i[1];
    if (!n || !s) return;
    const o = ((r = this.previousScreenSize) == null ? void 0 : r[0]) !== n || ((a = this.previousScreenSize) == null ? void 0 : a[1]) !== s;
    (!this.linkIndexTexture || o) && ((l = this.pickingReadback) == null || l.cancel(), this.linkIndexFbo && !this.linkIndexFbo.destroyed && this.linkIndexFbo.destroy(), this.linkIndexTexture && !this.linkIndexTexture.destroyed && this.linkIndexTexture.destroy(), this.linkIndexTexture = e.createTexture({
      width: n,
      height: s,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER
    }), this.linkIndexFbo = e.createFramebuffer({
      width: n,
      height: s,
      colorAttachments: [this.linkIndexTexture]
    }), this.previousScreenSize = [n, s], this.isLinkIndexBufferStale = !0);
  }
  updateSampledLinksGrid() {
    if (!this.isEnabled) return;
    const { store: { screenSize: e }, config: { linkSamplingDistance: t }, device: i } = this;
    let n = t ?? Math.min(...e) / 2;
    n === 0 && (n = E.linkSamplingDistance);
    const s = Math.ceil(e[0] / n), o = Math.ceil(e[1] / n);
    s === 0 || o === 0 || (!this.sampledLinksFbo || this.sampledLinksFbo.width !== s || this.sampledLinksFbo.height !== o) && (this.sampledLinksFbo && !this.sampledLinksFbo.destroyed && this.sampledLinksFbo.destroy(), this.sampledLinksFbo = i.createFramebuffer({
      width: s,
      height: o,
      colorAttachments: ["rgba32float"]
    }));
  }
  updatePointsBuffer() {
    var a;
    if (!this.isEnabled) return;
    const { device: e, data: t, store: i } = this;
    if (t.linksNumber === void 0 || t.links === void 0 || !i.pointsTextureSize) return;
    this.isLinkIndexBufferStale = !0, this.discardPendingPick();
    const n = new Float32Array(t.linksNumber * 2), s = new Float32Array(t.linksNumber * 2);
    for (let l = 0; l < t.linksNumber; l++) {
      const c = t.links[l * 2], d = t.links[l * 2 + 1], u = t.isPointIndex(c) && t.isPointIndex(d), f = u ? c : 0, p = u ? d : 0, m = f % i.pointsTextureSize, g = Math.floor(f / i.pointsTextureSize), v = p % i.pointsTextureSize, x = Math.floor(p / i.pointsTextureSize);
      n[l * 2] = m, n[l * 2 + 1] = g, s[l * 2] = v, s[l * 2 + 1] = x;
    }
    const o = (((a = this.pointABuffer) == null ? void 0 : a.byteLength) ?? 0) / (Float32Array.BYTES_PER_ELEMENT * 2);
    !this.pointABuffer || o !== t.linksNumber ? (this.pointABuffer && !this.pointABuffer.destroyed && this.pointABuffer.destroy(), this.pointABuffer = e.createBuffer({
      data: n,
      usage: P.VERTEX | P.COPY_DST
    })) : this.pointABuffer.write(n), !this.pointBBuffer || o !== t.linksNumber ? (this.pointBBuffer && !this.pointBBuffer.destroyed && this.pointBBuffer.destroy(), this.pointBBuffer = e.createBuffer({
      data: s,
      usage: P.VERTEX | P.COPY_DST
    })) : this.pointBBuffer.write(s);
    const r = new Float32Array(t.linksNumber);
    for (let l = 0; l < t.linksNumber; l++)
      r[l] = l;
    !this.linkIndexBuffer || o !== t.linksNumber ? (this.linkIndexBuffer && !this.linkIndexBuffer.destroyed && this.linkIndexBuffer.destroy(), this.linkIndexBuffer = e.createBuffer({
      data: r,
      usage: P.VERTEX | P.COPY_DST
    })) : this.linkIndexBuffer.write(r), this.setDrawCurveCommandAttributes({
      pointA: this.pointABuffer,
      pointB: this.pointBBuffer,
      linkIndices: this.linkIndexBuffer
    }), this.fillSampledLinksFboCommand && this.fillSampledLinksFboCommand.setAttributes({
      pointA: this.pointABuffer,
      pointB: this.pointBBuffer,
      linkIndices: this.linkIndexBuffer
    }), this.updateSampledLinksGrid(), this.config.highlightedLinkIndices !== void 0 && this.updateLinkStatus();
  }
  updateColor() {
    if (!this.isEnabled) return;
    const { data: e } = this, t = e.linksNumber ?? 0;
    this.isLinkIndexBufferStale = !0;
    const i = e.linkColors ?? new Float32Array(t * 4).fill(0), { source: n, target: s, previous: o } = de(
      this.device,
      i,
      this.sourceColorBuffer,
      this.targetColorBuffer,
      this.previousColorData,
      4
    );
    this.sourceColorBuffer = n, this.targetColorBuffer = s, this.previousColorData = o, this.setDrawCurveCommandAttributes({
      ...this.sourceColorBuffer && { sourceColor: this.sourceColorBuffer },
      ...this.targetColorBuffer && { targetColor: this.targetColorBuffer }
    });
  }
  updateWidth() {
    if (!this.isEnabled) return;
    const { data: e } = this, t = e.linksNumber ?? 0;
    this.isLinkIndexBufferStale = !0;
    const i = e.linkWidths ?? new Float32Array(t).fill(0), { source: n, target: s, previous: o, sourceData: r } = de(
      this.device,
      i,
      this.sourceWidthBuffer,
      this.targetWidthBuffer,
      this.previousWidthData,
      1
    );
    this.sourceWidthBuffer = n, this.targetWidthBuffer = s, this.previousWidthData = o, this.sourceWidthData = r, this.setDrawCurveCommandAttributes({
      ...this.sourceWidthBuffer && { sourceWidth: this.sourceWidthBuffer },
      ...this.targetWidthBuffer && { targetWidth: this.targetWidthBuffer }
    });
  }
  updateArrow() {
    if (!this.isEnabled) return;
    const { device: e, data: t } = this;
    this.isLinkIndexBufferStale = !0;
    const i = t.linksNumber ?? 0, n = t.linkArrows ? new Float32Array(t.linkArrows) : new Float32Array(i);
    this.arrowBuffer = Ge(e, this.arrowBuffer, n), this.setDrawCurveCommandAttributes({ arrow: this.arrowBuffer });
  }
  updateStyle() {
    if (!this.isEnabled) return;
    const { device: e, data: t } = this;
    t.linksNumber === void 0 || t.linkStyles === void 0 || (this.linkStyleBuffer = Ge(e, this.linkStyleBuffer, t.linkStyles), this.setDrawCurveCommandAttributes({ linkStyle: this.linkStyleBuffer }));
  }
  getLinkStatusState(e) {
    const t = e * e * 4;
    return (!this._linkStatusState || this._linkStatusState.length !== t) && (this._linkStatusState = new Float32Array(t)), this._linkStatusState;
  }
  updateLinkStatus() {
    if (!this.isEnabled) return;
    const { device: e, config: t, data: i } = this, n = i.linksNumber ?? 0;
    if (this.isLinkIndexBufferStale = !0, !n) {
      this.linkStatusTexture || this.ensureLinkStatusPlaceholder();
      return;
    }
    const { highlightedLinkIndices: s } = t;
    if (s === void 0) {
      this.linkStatusTexture || this.ensureLinkStatusPlaceholder(), this.linkStatusTextureSize = 0;
      return;
    }
    const o = Math.ceil(Math.sqrt(n));
    this.linkStatusTextureSize = o;
    const r = this.getLinkStatusState(o);
    this._linkStatusMask.set(s, n);
    const a = this._linkStatusMask;
    for (let c = 0; c < n; c++)
      r[c * 4] = a.has(c) ? 0 : 1;
    const l = {
      data: r,
      bytesPerRow: C("rgba32float", o),
      mipLevel: 0,
      x: 0,
      y: 0
    };
    !this.linkStatusTexture || this.linkStatusTexture.width !== o || this.linkStatusTexture.height !== o ? (this.linkStatusTexture && !this.linkStatusTexture.destroyed && this.linkStatusTexture.destroy(), this.linkStatusTexture = e.createTexture({
      width: o,
      height: o,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER | S.COPY_DST
    }), this.linkStatusTexture.copyImageData(l)) : this.linkStatusTexture.copyImageData(l);
  }
  updateCurveLineGeometry() {
    var s, o;
    if (!this.isEnabled) return;
    const { device: e, config: { curvedLinks: t, curvedLinkSegments: i } } = this;
    this.isLinkIndexBufferStale = !0, this.curveLineGeometry = Li(t ? i : 1);
    const n = new Float32Array(this.curveLineGeometry.length * 2);
    for (let r = 0; r < this.curveLineGeometry.length; r++)
      n[r * 2] = this.curveLineGeometry[r][0], n[r * 2 + 1] = this.curveLineGeometry[r][1];
    !this.curveLineBuffer || this.curveLineBuffer.byteLength !== n.byteLength ? (this.curveLineBuffer && !this.curveLineBuffer.destroyed && this.curveLineBuffer.destroy(), this.curveLineBuffer = e.createBuffer({
      data: n,
      usage: P.VERTEX | P.COPY_DST
    })) : this.curveLineBuffer.write(n), this.setDrawCurveCommandAttributes({ position: this.curveLineBuffer }), (s = this.drawCurveCommand) == null || s.setVertexCount(this.curveLineGeometry.length), (o = this.drawCurvePickingCommand) == null || o.setVertexCount(this.curveLineGeometry.length);
  }
  /**
   * Re-applies the blend state to the link pipeline when `linkBlending` changes.
   * `setParameters` can trigger a pipeline rebuild, so this only runs on an actual change.
   */
  updateLinkBlending() {
    var t;
    const e = this.config.linkBlending;
    e !== this.isLinkBlendingActive && ((t = this.drawCurveCommand) == null || t.setParameters(this.getLinkBlendParameters(e)), this.isLinkBlendingActive = e, this.isLinkIndexBufferStale = !0);
  }
  getSampledLinkPositionsMap(e = 2) {
    if (e === 3) {
      const n = /* @__PURE__ */ new Map(), s = this.fillAndReadSampledLinksFbo();
      if (!s) return n;
      const o = this.getSampledLinkMidZ(s);
      for (let r = 0; r < s.length / 4; r++) {
        const a = s[r * 4], l = s[r * 4 + 1], c = s[r * 4 + 2], d = s[r * 4 + 3];
        if (a !== void 0 && a >= 0 && l !== void 0 && c !== void 0 && d !== void 0) {
          const u = Math.round(a);
          n.set(u, [l, c, (o == null ? void 0 : o.get(u)) ?? 0, d]);
        }
      }
      return n;
    }
    const t = /* @__PURE__ */ new Map(), i = this.fillAndReadSampledLinksFbo();
    if (!i) return t;
    for (let n = 0; n < i.length / 4; n++) {
      const s = i[n * 4], o = i[n * 4 + 1], r = i[n * 4 + 2], a = i[n * 4 + 3];
      s !== void 0 && s >= 0 && o !== void 0 && r !== void 0 && a !== void 0 && t.set(Math.round(s), [o, r, a]);
    }
    return t;
  }
  getSampledLinks(e = 2) {
    const t = [], i = [], n = [], s = this.fillAndReadSampledLinksFbo();
    if (!s) return { indices: t, positions: i, angles: n };
    const o = e === 3 ? this.getSampledLinkMidZ(s) : void 0;
    for (let r = 0; r < s.length / 4; r++) {
      const a = s[r * 4], l = s[r * 4 + 1], c = s[r * 4 + 2], d = s[r * 4 + 3];
      if (a !== void 0 && a >= 0 && l !== void 0 && c !== void 0 && d !== void 0) {
        const u = Math.round(a);
        t.push(u), i.push(l, c), e === 3 && i.push((o == null ? void 0 : o.get(u)) ?? 0), n.push(d);
      }
    }
    return { indices: t, positions: i, angles: n };
  }
  /**
   * Re-renders the screen-space link index buffer ([index, 0, 0, validity] per
   * pixel). Runs only when `isLinkIndexBufferStale` — while the scene is
   * static, hover detection re-reads the existing buffer and never touches the
   * link set. The pass renders through the 3D-aware draw shaders (renderMode 1),
   * so perspective, curved links and behind-camera culling match the visible links.
   */
  updateLinkIndexBuffer() {
    if (!this.isEnabled || !this.isLinkIndexBufferStale) return;
    this.updateLinkIndexFbo();
    const { config: e, points: t, store: i } = this;
    if (!t || !t.currentPositionTexture || t.currentPositionTexture.destroyed || (t.exitTexture || t.updateExit(), !t.exitTexture || t.exitTexture.destroyed) || !this.data.linksNumber || !this.store.isLinkHoveringEnabled || !this.linkIndexFbo || !this.drawLineUniformStore || !this.linkStatusTexture || !this.linkIndexTexture || this.linkIndexTexture.destroyed) return;
    this.drawCurvePickingCommand || (this.drawCurvePickingCommand = this.createDrawCurveCommand(this.getLinkBlendParameters(!1)));
    const n = e.highlightedLinkIndices !== void 0;
    this.drawLineUniformStore.setUniforms({
      drawLineUniforms: {
        transformationMatrix: i.transformationMatrix4x4,
        widthScale: e.linkWidthScale,
        linkArrowsSizeScale: e.linkArrowsSizeScale,
        spaceSize: i.adjustedSpaceSize,
        screenSize: L(i.screenSize, [0, 0]),
        linkVisibilityDistanceRange: L(e.linkVisibilityDistanceRange, [0, 0]),
        linkVisibilityMinTransparency: e.linkVisibilityMinTransparency,
        linkOpacity: e.linkOpacity,
        greyoutOpacity: e.linkGreyoutOpacity,
        curvedWeight: e.curvedLinkWeight,
        curvedLinkControlPointDistance: e.curvedLinkControlPointDistance,
        curvedLinkSegments: e.curvedLinks ? e.curvedLinkSegments : 1,
        scaleLinksOnZoom: e.scaleLinksOnZoom ? 1 : 0,
        maxPointSize: i.maxPointSize,
        renderMode: 1,
        // Index rendering for picking
        hoveredLinkIndex: i.hoveredLinkIndex ?? -1,
        hoveredLinkWidthIncrease: e.hoveredLinkWidthIncrease,
        isLinkHighlightingActive: n ? 1 : 0,
        linkStatusTextureSize: this.linkStatusTextureSize,
        focusedLinkIndex: e.focusedLinkIndex ?? -1,
        focusedLinkWidthIncrease: e.focusedLinkWidthIncrease,
        transitionProgress: this.transitionProgress,
        animateColors: this.shouldAnimateLinkColors ? 1 : 0,
        animateWidths: this.shouldAnimateLinkWidths ? 1 : 0,
        animatePositions: this.shouldAnimatePositions ? 1 : 0,
        // Read-time NaN resolution of endpoint colors needs the config default.
        // Cached parse — draw() runs per frame, so no color-string parsing here.
        pointDefaultColor: B(this.data.defaultRgba, [0, 0, 0, 1]),
        linkColorInterpolateFromEndpoints: e.linkColorInterpolateFromEndpoints ? 1 : 0,
        // Mirrors the visible mode (not this pipeline's own blend state, which is
        // always off): greyed links hidden by unblended rendering must also be
        // absent from the index buffer, and links visible in blended mode pickable.
        linkBlending: e.linkBlending ? 1 : 0,
        pixelRatio: e.pixelRatio
      },
      drawLineFragmentUniforms: {
        renderMode: 1,
        // Index rendering for picking
        linkDashLength: e.linkDashLength,
        linkDashGap: e.linkDashGap,
        linkColorInterpolateFromEndpoints: e.linkColorInterpolateFromEndpoints ? 1 : 0,
        hoveredLinkIndex: i.hoveredLinkIndex ?? -1,
        hoveredLinkColor: B(i.hoveredLinkColor, [-1, -1, -1, -1]),
        // Picking ignores this (renderMode > 0), but the uniform block must stay complete.
        linkBlending: e.linkBlending ? 1 : 0
      }
    }), this.drawCurvePickingCommand.setBindings({
      positionsTexture: t.currentPositionTexture,
      exitTexture: t.exitTexture,
      linkStatus: this.linkStatusTexture,
      // Never-sampled stand-in when the gradient is off; see the visible-pass binding.
      pointColorsTexture: t.pointColorsTexture ?? t.currentPositionTexture
    }), this.drawCurvePickingCommand.setInstanceCount(this.data.linksNumber ?? 0);
    const s = this.device.beginRenderPass({
      framebuffer: this.linkIndexFbo,
      // Clear framebuffer to transparent black (luma.gl default would be opaque black)
      clearColor: [0, 0, 0, 0]
    });
    this.drawCurvePickingCommand.draw(s), s.end(), this.isLinkIndexBufferStale = !1;
  }
  /**
   * Synchronous link pick at the current cursor position: refreshes the link
   * index buffer if stale and reads the cursor pixel with a blocking
   * `readPixels`. Reserved for interactions that need the result in the same
   * event (clicks, long-presses) — frame-loop hover uses the async path.
   */
  pickLinkSync() {
    this.updateLinkIndexBuffer();
    const e = this.getCursorPickingPixel();
    if (!e || !this.linkIndexFbo || this.linkIndexFbo.destroyed) return;
    const t = N(this.device, this.linkIndexFbo, e.x, e.y, 1, 1);
    return st(t);
  }
  /**
   * Starts an asynchronous link pick at the current cursor position. The
   * result is collected one or more frames later via `takePickLinkResult()` —
   * no GPU→CPU stall. Returns whether the detection was issued (or is
   * structurally impossible): `false` only for the retryable case — the
   * readback slot still occupied — so the caller keeps its trigger armed.
   */
  requestPickLink() {
    var n;
    if ((n = this.pickingReadback) != null && n.inFlight) return !1;
    if (this.updateLinkIndexBuffer(), !this.linkIndexFbo || this.linkIndexFbo.destroyed) return !0;
    const e = this.device.gl, t = this.linkIndexFbo.handle;
    if (!e || !t) return !0;
    this.pickingReadback || (this.pickingReadback = new ae(e, 4));
    const i = this.getCursorPickingPixel();
    return i ? this.pickingReadback.issue(t, i.x, i.y, 1, 1) : !0;
  }
  /**
   * Drops an in-flight async link pick. Called when the pending result can no
   * longer be trusted: a synchronous pick superseded it, or the link data it
   * was rasterized from was replaced.
   */
  discardPendingPick() {
    var e;
    (e = this.pickingReadback) == null || e.cancel();
  }
  /**
   * Collects the result of a `requestPickLink()` once the GPU finished the
   * copy. Returns `undefined` while nothing is ready, `null` for "no link
   * under the cursor", or the picked link index.
   */
  takePickLinkResult() {
    if (!this.pickingReadback) return;
    const e = this.pickingReadback.poll();
    if (e)
      return st(e) ?? null;
  }
  /** A link's width as `draw-curve-line.vert` blends it at `progress` of a width transition. */
  getAnimatedWidth(e, t, i) {
    var s;
    const n = (s = this.sourceWidthData) == null ? void 0 : s[e];
    return n === void 0 ? t : n + (t - n) * i;
  }
  setTransitionProgress(e, t = !1, i = !1, n = !1) {
    e !== this.transitionProgress && (t || i) && (this.isLinkIndexBufferStale = !0), this.transitionProgress = e, this.shouldAnimateLinkColors = t, this.shouldAnimateLinkWidths = i, this.shouldAnimatePositions = n;
  }
  /**
   * Destruction order matters
   * Models -> Framebuffers -> Textures -> UniformStores -> Buffers
   */
  destroy() {
    var e, t, i, n, s, o;
    (e = this.drawCurveCommand) == null || e.destroy(), this.drawCurveCommand = void 0, (t = this.drawCurvePickingCommand) == null || t.destroy(), this.drawCurvePickingCommand = void 0, this.isLinkBlendingActive = void 0, (i = this.fillSampledLinksFboCommand) == null || i.destroy(), this.fillSampledLinksFboCommand = void 0, (n = this.pickingReadback) == null || n.destroy(), this.pickingReadback = void 0, this.linkIndexFbo && !this.linkIndexFbo.destroyed && this.linkIndexFbo.destroy(), this.linkIndexFbo = void 0, this.sampledLinksFbo && !this.sampledLinksFbo.destroyed && this.sampledLinksFbo.destroy(), this.sampledLinksFbo = void 0, this.linkIndexTexture && !this.linkIndexTexture.destroyed && this.linkIndexTexture.destroy(), this.linkIndexTexture = void 0, this.linkStatusTexture && !this.linkStatusTexture.destroyed && this.linkStatusTexture.destroy(), this.linkStatusTexture = void 0, this.linkStatusTextureSize = 0, this._linkStatusState = void 0, this._linkStatusMask = new Ee(), this.previousScreenSize = void 0, this.isLinkIndexBufferStale = !0, (s = this.drawLineUniformStore) == null || s.destroy(), this.drawLineUniformStore = void 0, (o = this.fillSampledLinksUniformStore) == null || o.destroy(), this.fillSampledLinksUniformStore = void 0, this.pointABuffer && !this.pointABuffer.destroyed && this.pointABuffer.destroy(), this.pointABuffer = void 0, this.pointBBuffer && !this.pointBBuffer.destroyed && this.pointBBuffer.destroy(), this.pointBBuffer = void 0, this.sourceColorBuffer && !this.sourceColorBuffer.destroyed && this.sourceColorBuffer.destroy(), this.sourceColorBuffer = void 0, this.targetColorBuffer && !this.targetColorBuffer.destroyed && this.targetColorBuffer.destroy(), this.targetColorBuffer = void 0, this.previousColorData = void 0, this.sourceWidthBuffer && !this.sourceWidthBuffer.destroyed && this.sourceWidthBuffer.destroy(), this.sourceWidthBuffer = void 0, this.targetWidthBuffer && !this.targetWidthBuffer.destroyed && this.targetWidthBuffer.destroy(), this.targetWidthBuffer = void 0, this.previousWidthData = void 0, this.sourceWidthData = void 0, this.arrowBuffer && !this.arrowBuffer.destroyed && this.arrowBuffer.destroy(), this.arrowBuffer = void 0, this.linkStyleBuffer && !this.linkStyleBuffer.destroyed && this.linkStyleBuffer.destroy(), this.linkStyleBuffer = void 0, this.curveLineBuffer && !this.curveLineBuffer.destroyed && this.curveLineBuffer.destroy(), this.curveLineBuffer = void 0, this.curveLineGeometry = void 0, this.linkIndexBuffer && !this.linkIndexBuffer.destroyed && this.linkIndexBuffer.destroy(), this.linkIndexBuffer = void 0;
  }
  /**
   * The cursor pixel in the link index buffer (1:1 with the screen in CSS px;
   * `screenMousePosition` is already bottom-left-origin, matching the
   * framebuffer orientation), or `undefined` while the buffer or screen size
   * is unknown. Matches the old lookup shader: `floor(mouse / screen * size)`.
   */
  getCursorPickingPixel() {
    if (!this.linkIndexFbo || this.linkIndexFbo.destroyed) return;
    const [e, t] = this.store.screenSize;
    if (!e || !t) return;
    const i = Math.floor(this.store.screenMousePosition[0] * (this.linkIndexFbo.width / e)), n = Math.floor(this.store.screenMousePosition[1] * (this.linkIndexFbo.height / t));
    return {
      x: Math.min(Math.max(i, 0), this.linkIndexFbo.width - 1),
      y: Math.min(Math.max(n, 0), this.linkIndexFbo.height - 1)
    };
  }
  /**
   * Runs the sampled-links fill pass and reads it back.
   * Pixel layout: `[linkIndex, midX, midY, angle]`; cells no link wrote keep index `-1`.
   */
  fillAndReadSampledLinksFbo() {
    if (this.config.renderLinks === !1) {
      this.isSamplingHiddenLinks = !0;
      try {
        return this.updatePointsBuffer(), this.initPrograms(), this.readSampledLinksFbo();
      } finally {
        this.isSamplingHiddenLinks = !1, this.destroy();
      }
    }
    return this.readSampledLinksFbo();
  }
  readSampledLinksFbo() {
    if (!this.sampledLinksFbo || this.sampledLinksFbo.destroyed) return;
    const e = this.points;
    if (!(!(e != null && e.currentPositionTexture) || e.currentPositionTexture.destroyed) && (e.exitTexture || e.updateExit(), !(!e.exitTexture || e.exitTexture.destroyed))) {
      if (this.fillSampledLinksFboCommand && this.fillSampledLinksUniformStore) {
        this.fillSampledLinksFboCommand.setVertexCount(this.data.linksNumber ?? 0), this.fillSampledLinksUniformStore.setUniforms({
          fillSampledLinksUniforms: {
            transformationMatrix: this.store.transformationMatrix4x4,
            spaceSize: this.store.adjustedSpaceSize,
            screenSize: L(this.store.screenSize, [0, 0]),
            curvedWeight: this.config.curvedLinkWeight,
            curvedLinkControlPointDistance: this.config.curvedLinkControlPointDistance,
            curvedLinkSegments: this.config.curvedLinks ? this.config.curvedLinkSegments : 1
          }
        }), this.fillSampledLinksFboCommand.setBindings({
          positionsTexture: e.currentPositionTexture,
          exitTexture: e.exitTexture
        });
        const t = this.device.beginRenderPass({
          framebuffer: this.sampledLinksFbo,
          clearColor: [-1, -1, -1, -1]
        });
        this.fillSampledLinksFboCommand.draw(t), t.end();
      }
      return N(this.device, this.sampledLinksFbo);
    }
  }
  /**
   * Computes the midpoint z coordinate for each sampled link (3D mode only).
   * The sampled pixel has no free channel for z — the angle occupies it — so z is
   * recovered on the CPU from the endpoints' z in the position texture (alpha channel).
   */
  getSampledLinkMidZ(e) {
    var o;
    if (!this.store.is3D) return;
    const t = this.data.links, i = (o = this.points) == null ? void 0 : o.currentPositionFbo;
    if (!t || !i || i.destroyed) return;
    const n = N(this.device, i), s = /* @__PURE__ */ new Map();
    for (let r = 0; r < e.length / 4; r++) {
      const a = e[r * 4];
      if (a === void 0 || a < 0) continue;
      const l = Math.round(a), c = t[l * 2], d = t[l * 2 + 1];
      if (c === void 0 || d === void 0) continue;
      const u = n[c * 4 + 3] ?? 0, f = n[d * 4 + 3] ?? 0;
      s.set(l, (u + f) / 2);
    }
    return s;
  }
  createDrawCurveCommand(e) {
    var t;
    if (!this.drawLineUniformStore)
      throw new Error("Draw line uniforms must be initialized before creating link draw commands");
    return new D(this.device, {
      vs: Ii,
      fs: Fi,
      modules: [nt, Pe, Le],
      topology: "triangle-strip",
      vertexCount: ((t = this.curveLineGeometry) == null ? void 0 : t.length) ?? 0,
      attributes: this.getDrawCurveCommandAttributes(),
      bufferLayout: [
        { name: "position", format: "float32x2" },
        { name: "pointA", format: "float32x2", stepMode: "instance" },
        { name: "pointB", format: "float32x2", stepMode: "instance" },
        { name: "sourceColor", format: "float32x4", stepMode: "instance" },
        { name: "targetColor", format: "float32x4", stepMode: "instance" },
        { name: "sourceWidth", format: "float32", stepMode: "instance" },
        { name: "targetWidth", format: "float32", stepMode: "instance" },
        { name: "arrow", format: "float32", stepMode: "instance" },
        { name: "linkIndices", format: "float32", stepMode: "instance" },
        { name: "linkStyle", format: "float32", stepMode: "instance" }
      ],
      // luma types `defines` as Record<string, boolean>, but its runtime injects each
      // entry verbatim as `#define KEY value` — which is how the shared exit default
      // (variables.ts) reaches resolveColor in draw-curve-line.vert.
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...this.store.is3D ? { SPACE_3D: !0 } : {},
        EXIT_DEFAULT_COLOR_CHANNEL: G(Ae),
        EDGE_RAMP_PX: G(Ie)
      },
      bindings: {
        drawLineUniforms: this.drawLineUniformStore.getManagedUniformBuffer("drawLineUniforms"),
        drawLineFragmentUniforms: this.drawLineUniformStore.getManagedUniformBuffer("drawLineFragmentUniforms")
      },
      parameters: e
    });
  }
  getDrawCurveCommandAttributes() {
    const e = {};
    return this.curveLineBuffer && (e.position = this.curveLineBuffer), this.pointABuffer && (e.pointA = this.pointABuffer), this.pointBBuffer && (e.pointB = this.pointBBuffer), this.sourceColorBuffer && (e.sourceColor = this.sourceColorBuffer), this.targetColorBuffer && (e.targetColor = this.targetColorBuffer), this.sourceWidthBuffer && (e.sourceWidth = this.sourceWidthBuffer), this.targetWidthBuffer && (e.targetWidth = this.targetWidthBuffer), this.arrowBuffer && (e.arrow = this.arrowBuffer), this.linkIndexBuffer && (e.linkIndices = this.linkIndexBuffer), this.linkStyleBuffer && (e.linkStyle = this.linkStyleBuffer), e;
  }
  setDrawCurveCommandAttributes(e) {
    var t, i;
    (t = this.drawCurveCommand) == null || t.setAttributes(e), (i = this.drawCurvePickingCommand) == null || i.setAttributes(e);
  }
  /**
   * Builds the render pipeline parameters for the link draw commands.
   * Visible rendering follows `linkBlending`; picking passes `false`.
   * With `blend` enabled, uses standard source-over alpha blending; with it disabled,
   * fragments overwrite the framebuffer directly (no read-modify-write of the
   * destination pixel): links render opaque, the shaders hide greyed-out links and
   * discard fully transparent fragments (dash gaps), keyed on the `linkBlending`
   * uniform — which is why the picking command, unblended by construction, still
   * receives the visible mode's flag value.
   */
  getLinkBlendParameters(e) {
    const t = this.store.is3D, i = {
      ...T,
      // In 3D the quad is extruded in screen space, which can flip the winding —
      // back-face culling would drop those quads. Links depth-test against the
      // points (drawn first). Translucent (blended) links must NOT write depth:
      // their anti-aliased edges would otherwise reject the farther links behind
      // them and leave a dark outline hugging every link — they keep blending in
      // draw order instead. Opaque links (blend disabled) do write depth, so the
      // camera-nearest link wins where links cross.
      cullMode: t ? "none" : "back",
      depthWriteEnabled: t && !e,
      depthCompare: t ? "less-equal" : "always"
    };
    return e ? {
      ...i,
      blend: !0,
      blendColorOperation: "add",
      blendColorSrcFactor: "src-alpha",
      blendColorDstFactor: "one-minus-src-alpha",
      blendAlphaOperation: "add",
      blendAlphaSrcFactor: "one",
      blendAlphaDstFactor: "one-minus-src-alpha"
    } : { ...i, blend: !1 };
  }
  // Creates a 1×1 placeholder texture for the linkStatus sampler if none exists.
  // luma.gl silently skips the draw call when any declared sampler is unbound,
  // so this ensures a valid binding is always available. The shader won't sample
  // the placeholder — the isLinkHighlightingActive uniform guards that branch.
  ensureLinkStatusPlaceholder() {
    this.linkStatusTexture && !this.linkStatusTexture.destroyed || (this.linkStatusTexture = this.device.createTexture({
      width: 1,
      height: 1,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER | S.COPY_DST,
      data: new Float32Array(4).fill(0)
    }), this.linkStatusTextureSize = 0);
  }
}
class Ui {
  constructor(e, t) {
    this.eventTransform = ye, this.behavior = wt().scaleExtent([1e-6, 1 / 0]).on("start", (i) => {
      var s, o;
      this.isRunning = !0;
      const n = !!i.sourceEvent;
      n && (this.shouldEnableSimulationDuringZoomOverride = void 0), (o = (s = this.config).onZoomStart) == null || o.call(s, i, n);
    }).on("zoom", (i) => {
      var s, o;
      this.applyEventTransform(i.transform);
      const n = !!i.sourceEvent;
      (o = (s = this.config).onZoom) == null || o.call(s, i, n);
    }).on("end", (i) => {
      var s, o;
      this.isRunning = !1;
      const n = !!i.sourceEvent;
      (o = (s = this.config).onZoomEnd) == null || o.call(s, i, n);
    }), this.isRunning = !1, this.shouldEnableSimulationDuringZoomOverride = void 0, this.store = e, this.config = t;
  }
  /**
   * Makes `transform` the current view: stores it as `eventTransform` (read by
   * picking, radius scaling, and space↔screen conversion) and bakes it together
   * with the screen size into `store.transform`, the matrix every draw shader
   * projects with. The d3-zoom `'zoom'` handler routes through here; hosts that
   * drive the view themselves (`Graph.setViewTransform`) call it directly.
   */
  applyEventTransform(e) {
    this.eventTransform = e;
    const { eventTransform: { x: t, y: i, k: n }, store: { transform: s, screenSize: o } } = this, r = o[0], a = o[1];
    !r || !a || (re.projection(s, r, a), re.translate(s, s, [t, i]), re.scale(s, s, [n, n]), re.translate(s, s, [r / 2, a / 2]), re.scale(s, s, [r / 2, a / 2]), re.scale(s, s, [1, -1]));
  }
  /**
   * Returns the zoom transform that fits the given point positions into the viewport.
   *
   * @param positions Flat array of point coordinates as `[x0, y0, x1, y1, ...]` (number[] or Float32Array).
   * @param scale Optional scale factor to apply to the transform.
   * @param padding Padding around the viewport as a fraction of the viewport size (e.g. 0.1 = 10%).
   * @returns The zoom transform that fits the positions.
   */
  getTransform(e, t, i = 0.1) {
    if (e.length === 0) return this.eventTransform;
    const { store: { screenSize: n } } = this, s = n[0], o = n[1];
    if (!(s > 0) || !(o > 0)) return this.eventTransform;
    let r = 1 / 0, a = -1 / 0, l = 1 / 0, c = -1 / 0;
    for (let A = 0; A < e.length; A += 2) {
      const w = e[A], R = e[A + 1];
      !Number.isFinite(w) || !Number.isFinite(R) || (w < r && (r = w), w > a && (a = w), R < l && (l = R), R > c && (c = R));
    }
    if (!Number.isFinite(r) || !Number.isFinite(l)) return this.eventTransform;
    const d = [this.store.scaleX(r), this.store.scaleX(a)], u = [this.store.scaleY(l), this.store.scaleY(c)];
    d[0] === d[1] && (d[0] -= 0.5, d[1] += 0.5), u[0] === u[1] && (u[0] += 0.5, u[1] -= 0.5);
    const f = Z(s, o, this.config.viewPadding), p = f.width * (1 - i * 2) / (d[1] - d[0]), m = f.height * (1 - i * 2) / (u[0] - u[1]), g = j(t ?? Math.min(p, m), ...this.behavior.scaleExtent()), v = (d[1] + d[0]) / 2, x = (u[1] + u[0]) / 2, k = f.centerX - v * g, b = f.centerY - x * g;
    return ye.translate(k, b).scale(g);
  }
  getDistanceToPoint(e) {
    const { x: t, y: i, k: n } = this.eventTransform, s = this.getTransform(e, n), o = t - s.x, r = i - s.y;
    return Math.sqrt(o * o + r * r);
  }
  getMiddlePointTransform(e) {
    if (!Number.isFinite(e[0]) || !Number.isFinite(e[1])) return this.eventTransform;
    const { store: { screenSize: t }, eventTransform: { x: i, y: n, k: s } } = this, o = t[0], r = t[1], a = Z(o, r, this.config.viewPadding), l = (a.centerX - i) / s, c = (a.centerY - n) / s, d = this.store.scaleX(e[0]), u = this.store.scaleY(e[1]), f = (l + d) / 2, p = (c + u) / 2, m = 1, g = a.centerX - f * m, v = a.centerY - p * m;
    return ye.translate(g, v).scale(m);
  }
  convertScreenToSpacePosition(e) {
    const { eventTransform: { x: t, y: i, k: n }, store: { screenSize: s } } = this, o = s[0], r = s[1], a = (e[0] - t) / n, l = (e[1] - i) / n, c = [a, r - l];
    return c[0] -= (o - this.store.adjustedSpaceSize) / 2, c[1] -= (r - this.store.adjustedSpaceSize) / 2, c;
  }
  convertSpaceToScreenPosition(e) {
    const t = this.eventTransform.applyX(this.store.scaleX(e[0])), i = this.eventTransform.applyY(this.store.scaleY(e[1]));
    return [t, i];
  }
  convertSpaceToScreenRadius(e) {
    const { config: { scalePointsOnZoom: t, pixelRatio: i }, store: { maxPointSize: n }, eventTransform: { k: s } } = this;
    let o = e * 2;
    return t ? o *= s : o *= Math.min(5, Math.max(1, s * 0.01)), o <= 0 ? 0 : Math.min(Math.max(o, 1 / i), n) / 2;
  }
}
class _i {
  constructor(e, t, i) {
    this.isActive = !1, this.behavior = oi().subject((n) => {
      var o;
      if (this.transition.isActiveFor(F.Positions) || this.transition.isActiveFor(F.PointSizes)) return;
      const s = ((o = n.sourceEvent) == null ? void 0 : o.shiftKey) === !0;
      return this.store.hoveredPoint && !this.store.isSpaceKeyPressed && !s ? { x: n.x, y: n.y } : void 0;
    }).on("start", (n) => {
      var s, o;
      this.store.hoveredPoint && (this.store.draggingPointIndex = this.store.hoveredPoint.index, this.store.is3D && this.store.hoveredPoint.position.length === 3 && (this.store.dragPlanePoint3D = [...this.store.hoveredPoint.position], this.store.mousePosition3D = [...this.store.hoveredPoint.position]), this.isActive = !0, (o = (s = this.config).onDragStart) == null || o.call(s, n));
    }).on("drag", (n) => {
      var s, o;
      (o = (s = this.config).onDrag) == null || o.call(s, n);
    }).on("end", (n) => {
      var s, o;
      this.isActive = !1, this.store.draggingPointIndex = void 0, this.store.dragPlanePoint3D = void 0, (o = (s = this.config).onDragEnd) == null || o.call(s, n);
    }), this.store = e, this.config = t, this.transition = i;
  }
}
const ee = 0.01, ot = 0.05, Ue = 20, rt = 180, Te = 4e-3, at = 2e-5;
function lt(h, e) {
  let t = 1 / 0, i = -1 / 0, n = 1 / 0, s = -1 / 0, o = 1 / 0, r = -1 / 0;
  for (let f = 0; f < h.length; f += e) {
    const p = h[f], m = h[f + 1], g = e === 3 ? h[f + 2] : 0;
    p < t && (t = p), p > i && (i = p), m < n && (n = m), m > s && (s = m), g < o && (o = g), g > r && (r = g);
  }
  if (t > i) return { center: y.create(), radius: 1 };
  const a = y.fromValues((t + i) / 2, (n + s) / 2, (o + r) / 2), l = i - t, c = s - n, d = r - o, u = Math.max(Math.sqrt(l * l + c * c + d * d) / 2, 1e-6);
  return { center: a, radius: u };
}
class Ni {
  constructor(e, t) {
    this.isRunning = !1, this.target = y.create(), this.distance = 1, this.azimuth = 0, this.polar = Math.PI / 2, this.behavior = wt().scaleExtent([1e-3, 1 / 0]).on("start", (i) => {
      var n, s, o;
      this.stopRotationInertia(), this.lastRotationAt = performance.now(), this.isRunning = !0, i.sourceEvent && ((n = this.canvasSelection) == null || n.interrupt("cosmosCameraFit"), this.baseDistance = this.distance * i.transform.k, this.behavior.scaleExtent([
        this.baseDistance / (this.sceneRadius * Ue),
        this.baseDistance / (this.sceneRadius * ot)
      ])), (o = (s = this.config).onZoomStart) == null || o.call(s, i, !!i.sourceEvent);
    }).on("zoom", (i) => {
      var s, o, r;
      const n = i.transform;
      if (i.sourceEvent) {
        if (n.k !== this.previousTransform.k)
          this.stopRotationInertia(), this.distance = this.baseDistance / n.k;
        else {
          const a = n.x - this.previousTransform.x, l = n.y - this.previousTransform.y, c = ((s = i.sourceEvent) == null ? void 0 : s.shiftKey) === !0;
          if (this.store.isSpaceKeyPressed || c)
            this.stopRotationInertia(), this.pan(a, l);
          else {
            const d = i.sourceEvent, u = d.type === "mousemove" || d.type === "touchmove" && d.touches.length === 1;
            this.rotate(a, l, u);
          }
        }
        this.updateMatrices();
      }
      this.previousTransform = n, (r = (o = this.config).onZoom) == null || r.call(o, i, !!i.sourceEvent);
    }).on("end", (i) => {
      var o, r, a;
      const n = performance.now(), s = (o = i.sourceEvent) == null ? void 0 : o.type;
      this.isRotationInertiaActive = this.config.cameraRotationInertia && (s === "mouseup" || s === "touchend") && n - this.lastRotationAt < 80 && Math.hypot(this.azimuthVelocity, this.polarVelocity) > at, this.lastInertiaAt = n, this.isRunning = this.isRotationInertiaActive, (a = (r = this.config).onZoomEnd) == null || a.call(r, i, !!i.sourceEvent);
    }), this.view = Q.create(), this.projection = Q.create(), this.viewProjection = Q.create(), this.eye = y.create(), this.baseDistance = 1, this.previousTransform = ye, this.aspect = 1, this.viewport = Z(1, 1, void 0), this.sceneRadius = 1, this.isRotationInertiaActive = !1, this.azimuthVelocity = 0, this.polarVelocity = 0, this.lastRotationAt = 0, this.lastInertiaAt = 0, this.store = e, this.config = t;
  }
  get viewProjectionMatrix() {
    return Array.from(this.viewProjection);
  }
  /**
   * Returns the perspective scale at a world-space position in CSS pixels per
   * space unit. This mirrors the 3D point shader's `pxPerSpaceUnit` helper.
   */
  getPixelsPerSpaceUnit(e) {
    const [t, i, n] = e, s = this.viewProjection[3] * t + this.viewProjection[7] * i + this.viewProjection[11] * n + this.viewProjection[15], o = this.store.screenSize[1];
    if (!Number.isFinite(s) || s <= 0 || !o) return;
    const r = this.projection[5];
    return 0.5 * o * r / s;
  }
  setViewport(e, t) {
    this.aspect = t === 0 ? 1 : e / t, this.viewport = Z(e, t, this.config.viewPadding), this.updateMatrices();
  }
  setOrbit(e, t, i, n) {
    this.stopRotationInertia(), this.azimuth = e, this.polar = j(t, ee, Math.PI - ee), this.distance = i, y.copy(this.target, n), this.updateMatrices();
  }
  /** Current orbit state (target in space coordinates, distance, and azimuth/polar in radians). */
  getState() {
    return {
      target: [this.target[0], this.target[1], this.target[2]],
      distance: this.distance,
      azimuth: this.azimuth,
      polar: this.polar
    };
  }
  /**
   * Applies a partial orbit state for programmatic camera control, optionally
   * animated. Cancels an in-progress fit animation (the two share a transition
   * slot) and re-seeds the d3-zoom gesture baseline so the next wheel/drag
   * continues from the new state.
   *
   * When the new distance is beyond the current `sceneRadius` dolly range
   * (e.g. jumping to rescaled space after an init fit on raw input bounds),
   * `sceneRadius` is grown so auto near/far planes and wheel dolly limits stay
   * consistent with the new framing.
   */
  setState(e, t, i = 0) {
    this.stopRotationInertia(), t == null || t.interrupt("cosmosCameraFit");
    const n = this.getState(), s = { ...n, ...e };
    if (s.distance = Math.max(s.distance, 1e-3), s.polar = j(s.polar, ee, Math.PI - ee), this.ensureSceneRadiusCoversDistance(s.distance), i > 0 && t) {
      const o = y.fromValues(n.target[0], n.target[1], n.target[2]), r = y.fromValues(s.target[0], s.target[1], s.target[2]);
      t.transition("cosmosCameraFit").ease(Re).duration(i).tween("cosmos-camera-state", () => (a) => {
        var l;
        y.lerp(this.target, o, r, a), this.distance = n.distance + (s.distance - n.distance) * a, this.azimuth = n.azimuth + (s.azimuth - n.azimuth) * a, this.polar = n.polar + (s.polar - n.polar) * a, this.updateMatrices(), (l = this.onUpdate) == null || l.call(this);
      }).on("end", () => this.reseedZoomState(t));
      return;
    }
    y.set(this.target, s.target[0], s.target[1], s.target[2]), this.distance = s.distance, this.azimuth = s.azimuth, this.polar = s.polar, this.updateMatrices(), t && this.reseedZoomState(t);
  }
  /**
   * Places the camera at `eye` looking at the center of the given positions
   * (used by the `cameraInitialPosition` config option).
   */
  setEyePosition(e, t, i) {
    const { center: n, radius: s } = lt(t, i);
    this.sceneRadius = s;
    const o = y.sub(y.create(), y.fromValues(e[0], e[1], e[2]), n), r = Math.max(y.length(o), 1e-6);
    this.setOrbit(
      Math.atan2(o[0], o[2]),
      Math.acos(j(o[1] / r, -1, 1)),
      r,
      n
    );
  }
  /**
   * Computes the orbit target and distance that frame the given positions,
   * keeping the current view direction. The distance is calculated against the
   * current camera axes instead of the bounding-sphere radius, avoiding excess
   * space around flattened or depth-skewed 3D point clouds.
   *
   * @param positions Flat array of point coordinates with the given stride.
   * @param dimensions Coordinates per point: `2` (`z = 0`) or `3`.
   * @param padding Padding around the viewport as a fraction of the viewport size (e.g. 0.1 = 10%).
   */
  getFitOrbit(e, t, i = 0.1) {
    const { center: n, radius: s } = lt(e, t), o = this.config.cameraFov * Math.PI / 180, r = 2 * Math.atan(Math.tan(o / 2) * this.aspect), a = j(1 - i * 2, 0.1, 1), l = Math.sin(this.polar), c = y.fromValues(-l * Math.sin(this.azimuth), -Math.cos(this.polar), -l * Math.cos(this.azimuth)), d = y.normalize(y.create(), y.cross(y.create(), c, y.fromValues(0, 1, 0))), u = y.cross(y.create(), d, c), f = Math.tan(r / 2) * a * this.viewport.width / (this.store.screenSize[0] || 1), p = Math.tan(o / 2) * a * this.viewport.height / (this.store.screenSize[1] || 1);
    let m = 1e-5;
    for (let g = 0; g < e.length; g += t) {
      const v = e[g], x = e[g + 1], k = t === 3 ? e[g + 2] : 0;
      if (!Number.isFinite(v) || !Number.isFinite(x) || !Number.isFinite(k)) continue;
      const b = v - n[0], I = x - n[1], A = k - n[2], w = b * c[0] + I * c[1] + A * c[2], R = Math.abs(b * d[0] + I * d[1] + A * d[2]), _ = Math.abs(b * u[0] + I * u[1] + A * u[2]);
      m = Math.max(
        m,
        -w + R / f,
        -w + _ / p,
        -w + s * 0.01
      );
    }
    return { target: n, distance: m, radius: s };
  }
  /** Updates the clipping and dolly bounds without changing the current framing. */
  setSceneRadius(e) {
    this.sceneRadius = e;
  }
  /**
   * If `distance` lies outside the gesture dolly range for the current
   * `sceneRadius`, grow the radius to the sphere that `getFitOrbit` would
   * frame at that distance (padding 0). Never shrinks — a prior `fitView` with
   * a larger cloud stays authoritative.
   *
   * Without this, `setCameraState` to a far framing after an init fit on raw
   * (pre-rescale) bounds keeps a tiny `sceneRadius`, so auto near/far collapse
   * to a thin depth shell and most of the cloud is clipped.
   */
  ensureSceneRadiusCoversDistance(e) {
    if (e <= this.sceneRadius * Ue) return;
    const t = this.config.cameraFov * Math.PI / 180, i = 2 * Math.atan(Math.tan(t / 2) * this.aspect), n = e * Math.sin(Math.min(i, t) / 2);
    this.sceneRadius = Math.max(this.sceneRadius, n);
  }
  /**
   * Frames the given positions, animating the orbit target and distance.
   * Mirrors the 2D `fitView` semantics (`easeQuadInOut`, d3 transition on the canvas).
   */
  fitToPositions(e, t, i, n = 0.1, s = 0) {
    if (this.stopRotationInertia(), t.length === 0) return;
    const { target: o, distance: r, radius: a } = this.getFitOrbit(t, i, n);
    if (this.sceneRadius = a, s === 0)
      e.interrupt("cosmosCameraFit"), y.copy(this.target, o), this.distance = r, this.updateMatrices(), this.reseedZoomState(e);
    else {
      const l = y.clone(this.target), c = this.distance;
      e.transition("cosmosCameraFit").ease(Re).duration(s).tween("cosmos-camera-fit", () => (d) => {
        var u;
        y.lerp(this.target, l, o, d), this.distance = c + (r - c) * d, this.updateMatrices(), (u = this.onUpdate) == null || u.call(this);
      }).on("end", () => this.reseedZoomState(e));
    }
  }
  /**
   * Projects a 3D space position to screen coordinates.
   * @returns `[x, y]` in the screen coordinate system, or `[NaN, NaN]` if the
   * position is behind the camera.
   */
  project(e) {
    const [t, i] = this.store.screenSize, n = [0, 0, 0, 0], s = this.viewProjection;
    for (let r = 0; r < 4; r += 1)
      n[r] = s[r] * e[0] + s[4 + r] * e[1] + s[8 + r] * e[2] + s[12 + r];
    const o = n[3];
    return o <= 0 ? [NaN, NaN] : [
      (n[0] / o + 1) / 2 * t,
      (1 - n[1] / o) / 2 * i
    ];
  }
  /**
   * Unprojects a screen position onto the camera-facing plane through `planePoint`
   * (the plane perpendicular to the view direction). Used for dragging points in 3D:
   * the dragged point moves in the plane of its original depth.
   * @returns The intersection in space coordinates, or `planePoint` when the
   * ray is parallel to the plane (degenerate case).
   */
  unprojectOnPlane(e, t) {
    const [i, n] = this.store.screenSize;
    if (!i || !n) return t;
    const s = Q.invert(Q.create(), this.viewProjection);
    if (!s) return t;
    const o = 2 * e[0] / i - 1, r = 1 - 2 * e[1] / n, a = y.transformMat4(y.create(), [o, r, -1], s), l = y.transformMat4(y.create(), [o, r, 1], s), c = y.normalize(y.create(), y.sub(y.create(), l, a)), d = y.normalize(y.create(), y.sub(y.create(), this.target, this.eye)), u = y.dot(d, c);
    if (Math.abs(u) < 1e-9) return t;
    const f = y.fromValues(t[0], t[1], t[2]), p = y.dot(d, y.sub(y.create(), f, a)) / u, m = y.scaleAndAdd(y.create(), a, c, p);
    return [m[0], m[1], m[2]];
  }
  /**
   * Recomputes the view, projection and view-projection matrices from the current
   * orbit state and publishes the result to the `Store`.
   */
  updateMatrices() {
    const { cameraFov: e, cameraNear: t, cameraFar: i } = this.config, n = Math.sin(this.polar);
    y.set(
      this.eye,
      this.target[0] + this.distance * n * Math.sin(this.azimuth),
      this.target[1] + this.distance * Math.cos(this.polar),
      this.target[2] + this.distance * n * Math.cos(this.azimuth)
    ), Q.lookAt(this.view, this.eye, this.target, [0, 1, 0]);
    const s = t ?? Math.max(this.distance - this.sceneRadius * 2, this.sceneRadius * 0.01), o = Math.max(i ?? this.distance + this.sceneRadius * 2, s * 1.01);
    Q.perspective(this.projection, e * Math.PI / 180, this.aspect, s, o);
    const [r, a] = this.store.screenSize;
    this.projection[8] = r > 0 ? 1 - 2 * this.viewport.centerX / r : 0, this.projection[9] = a > 0 ? 2 * this.viewport.centerY / a - 1 : 0, Q.multiply(this.viewProjection, this.projection, this.view), this.store.viewProjection3D = this.viewProjectionMatrix, this.store.depthFadeRange[0] = Math.max(this.distance - this.sceneRadius, 0), this.store.depthFadeRange[1] = this.distance + this.sceneRadius;
  }
  /**
   * Resets d3-zoom to the identity transform so that `k = 1` corresponds to the
   * current camera distance. Without this, the first wheel event after a
   * programmatic fit would jump to a stale dolly level. Also refreshes the dolly
   * limits (`distance = baseDistance / k`, so the scale extent bounds map inversely
   * onto the allowed distance range).
   */
  reseedZoomState(e) {
    this.baseDistance = this.distance, this.behavior.scaleExtent([
      this.baseDistance / (this.sceneRadius * Ue),
      this.baseDistance / (this.sceneRadius * ot)
    ]), e.call(this.behavior.transform, ye);
  }
  stopRotationInertia() {
    this.isRotationInertiaActive && (this.isRunning = !1), this.isRotationInertiaActive = !1, this.azimuthVelocity = 0, this.polarVelocity = 0, this.lastRotationAt = 0;
  }
  updateRotationInertia(e) {
    var s;
    if (!this.isRotationInertiaActive) return;
    if (!this.config.cameraRotationInertia || !this.store.is3D) {
      this.stopRotationInertia();
      return;
    }
    const t = Math.max(0, e - this.lastInertiaAt);
    this.lastInertiaAt = e;
    const i = Math.exp(-t / rt), n = rt * (1 - i);
    this.azimuth += this.azimuthVelocity * n, this.polar = j(this.polar + this.polarVelocity * n, ee, Math.PI - ee), this.azimuthVelocity *= i, this.polarVelocity *= i, Math.hypot(this.azimuthVelocity, this.polarVelocity) <= at && this.stopRotationInertia(), this.updateMatrices(), (s = this.onUpdate) == null || s.call(this);
  }
  rotate(e, t, i) {
    const n = this.azimuth, s = this.polar, o = this.store.screenSize[1] || 1;
    if (this.azimuth -= 2 * Math.PI * e / o, this.polar = j(this.polar - 2 * Math.PI * t / o, ee, Math.PI - ee), !i || !this.config.cameraRotationInertia) {
      this.stopRotationInertia();
      return;
    }
    const r = performance.now(), a = Math.max(1, r - this.lastRotationAt), l = j((this.azimuth - n) / a, -Te, Te), c = j((this.polar - s) / a, -Te, Te);
    this.azimuthVelocity = (this.azimuthVelocity + l) / 2, this.polarVelocity = (this.polarVelocity + c) / 2, this.lastRotationAt = r;
  }
  pan(e, t) {
    const i = this.store.screenSize[1] || 1, n = this.config.cameraFov * Math.PI / 180, s = 2 * this.distance * Math.tan(n / 2) / i, o = this.view;
    y.scaleAndAdd(this.target, this.target, [o[0], o[4], o[8]], -e * s), y.scaleAndAdd(this.target, this.target, [o[1], o[5], o[9]], t * s);
  }
}
const Mi = `#version 300 es
precision highp float;

in vec4 rgba;
out vec4 fragColor;

void main() {
  fragColor = rgba;
}`, Ei = `#version 300 es
precision highp float;

uniform sampler2D positionsTexture;
uniform sampler2D exitTexture;

in vec2 pointIndices;

out vec4 rgba;

void main() {
  rgba = vec4(0.0);

  ivec2 pointTexel = ivec2(pointIndices);

  // Absent points must not contribute to the centroid — a NaN position would
  // poison the sum and break the force for every point. (exit.G = current absence)
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  // Additive blend accumulates: [sum(x), sum(y), count, sum(z)].
  // z lives in the position alpha channel and is 0 in 2D mode.
  rgba = vec4(pointPosition.xy, 1.0, pointPosition.a);

  gl_Position = vec4(0.0, 0.0, 0.0, 1.0);
  gl_PointSize = 1.0;
}
`, Oi = `#version 300 es
precision highp float;

uniform sampler2D positionsTexture;
uniform sampler2D centermassTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceCenterUniforms {
  float centerForce;
  float alpha;
} forceCenter;

#define centerForce forceCenter.centerForce
#define alpha forceCenter.alpha
#else
uniform float centerForce;
uniform float alpha;
#endif

out vec4 fragColor;

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec4 velocity = vec4(0.0);
  vec4 centermassValues = texelFetch(centermassTexture, ivec2(0), 0);

  #ifdef SPACE_3D
  // Centermass accumulates [sum(x), sum(y), count, sum(z)]; z velocity goes to blue.
  vec3 centermassPosition = vec3(centermassValues.xy, centermassValues.a) / centermassValues.b;
  vec3 position = vec3(pointPosition.xy, pointPosition.a);
  vec3 distVector = centermassPosition - position;
  float dist = length(distVector);
  if (dist > 0.0) {
    float addV = alpha * centerForce * dist * 0.01;
    velocity.rgb += addV * (distVector / dist);
  }
  #else
  vec2 centermassPosition = centermassValues.xy / centermassValues.b;
  vec2 distVector = centermassPosition - pointPosition.xy;
  float dist = sqrt(dot(distVector, distVector));
  if (dist > 0.0) {
    float angle = atan(distVector.y, distVector.x);
    float addV = alpha * centerForce * dist * 0.01;
    velocity.rg += addV * vec2(cos(angle), sin(angle));
  }
  #endif

  fragColor = velocity;
}`, U = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec2 vertexCoord; // Vertex coordinates in normalized device coordinates

void main() {
    gl_Position = vec4(vertexCoord, 0, 1);
}
`;
class Vi extends Y {
  constructor() {
    super(...arguments), this.programsSpaceDimensions = 2;
  }
  create() {
    var n;
    const { device: e, store: t } = this, { pointsTextureSize: i } = t;
    if (i) {
      if (this.centermassTexture || (this.centermassTexture = e.createTexture({
        width: 1,
        height: 1,
        format: "rgba32float",
        usage: S.SAMPLE | S.RENDER | S.COPY_DST
      })), this.centermassTexture.copyImageData({
        data: new Float32Array(4).fill(0),
        bytesPerRow: C("rgba32float", 1),
        mipLevel: 0,
        x: 0,
        y: 0
      }), this.centermassFbo || (this.centermassFbo = e.createFramebuffer({
        width: 1,
        height: 1,
        colorAttachments: [this.centermassTexture]
      })), !this.pointIndices || this.previousPointsTextureSize !== t.pointsTextureSize) {
        this.pointIndices && !this.pointIndices.destroyed && this.pointIndices.destroy();
        const s = be(t.pointsTextureSize);
        this.pointIndices = e.createBuffer({
          data: s,
          usage: P.VERTEX | P.COPY_DST
        }), (n = this.calculateCentermassCommand) == null || n.setAttributes({
          pointIndices: this.pointIndices
        });
      }
      this.previousPointsTextureSize = i;
    }
  }
  initPrograms() {
    const { device: e, store: t, points: i } = this;
    !i || !t.pointsTextureSize || !this.centermassFbo || this.centermassFbo.destroyed || !this.centermassTexture || this.centermassTexture.destroyed || (this.programsSpaceDimensions !== t.spaceDimensions && (this.programsSpaceDimensions = t.spaceDimensions, this.runCommand && (this.runCommand.destroy(), this.runCommand = void 0)), this.forceVertexCoordBuffer || (this.forceVertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.forceUniformStore || (this.forceUniformStore = new z(e, {
      forceCenterUniforms: {
        uniformTypes: {
          centerForce: "f32",
          alpha: "f32"
        }
      }
    })), this.calculateCentermassCommand || (this.calculateCentermassCommand = new D(e, {
      fs: Mi,
      vs: Ei,
      topology: "point-list",
      attributes: {
        ...this.pointIndices && { pointIndices: this.pointIndices }
      },
      bufferLayout: [
        { name: "pointIndices", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0
      },
      bindings: {
        // All texture bindings will be set dynamically in run() method
      },
      parameters: {
        ...T,
        blend: !0,
        blendColorOperation: "add",
        blendColorSrcFactor: "one",
        blendColorDstFactor: "one",
        blendAlphaOperation: "add",
        blendAlphaSrcFactor: "one",
        blendAlphaDstFactor: "one",
        depthWriteEnabled: !1,
        depthCompare: "always"
      }
    })), this.calculateCentermassCommand.setVertexCount(this.data.pointsNumber ?? 0), this.runCommand || (this.runCommand = new D(e, {
      fs: Oi,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.forceVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...t.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        forceCenterUniforms: this.forceUniformStore.getManagedUniformBuffer("forceCenterUniforms")
        // All texture bindings will be set dynamically in run() method
      },
      parameters: T
    })));
  }
  run() {
    const { device: e, store: t, points: i } = this;
    if (!i || !this.calculateCentermassCommand || !this.runCommand || !this.forceUniformStore || !this.centermassFbo || !this.centermassTexture || !i.previousPositionTexture || i.previousPositionTexture.destroyed || !i.exitTexture || i.exitTexture.destroyed || !i.velocityFbo || i.velocityFbo.destroyed || t.pointsTextureSize !== this.previousPointsTextureSize || !this.pointIndices) return;
    const n = e.beginRenderPass({
      framebuffer: this.centermassFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.calculateCentermassCommand.setBindings({
      positionsTexture: i.previousPositionTexture,
      exitTexture: i.exitTexture
    }), this.calculateCentermassCommand.draw(n), n.end(), this.forceUniformStore.setUniforms({
      forceCenterUniforms: {
        centerForce: this.config.simulationCenter,
        alpha: t.alpha
      }
    }), this.runCommand.setBindings({
      positionsTexture: i.previousPositionTexture,
      centermassTexture: this.centermassTexture
    });
    const s = e.beginRenderPass({
      framebuffer: i.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.runCommand.draw(s), s.end();
  }
  /**
   * Destruction order matters
   * Models -> Framebuffers -> Textures -> UniformStores -> Buffers
   */
  destroy() {
    var e, t, i;
    (e = this.calculateCentermassCommand) == null || e.destroy(), this.calculateCentermassCommand = void 0, (t = this.runCommand) == null || t.destroy(), this.runCommand = void 0, this.centermassFbo && !this.centermassFbo.destroyed && this.centermassFbo.destroy(), this.centermassFbo = void 0, this.centermassTexture && !this.centermassTexture.destroyed && this.centermassTexture.destroy(), this.centermassTexture = void 0, (i = this.forceUniformStore) == null || i.destroy(), this.forceUniformStore = void 0, this.pointIndices && !this.pointIndices.destroyed && this.pointIndices.destroy(), this.pointIndices = void 0, this.forceVertexCoordBuffer && !this.forceVertexCoordBuffer.destroyed && this.forceVertexCoordBuffer.destroy(), this.forceVertexCoordBuffer = void 0, this.previousPointsTextureSize = void 0;
  }
}
const Wi = `#version 300 es
precision highp float;

precision highp int;

uniform sampler2D positionsTexture;
uniform sampler2D sizeTexture;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceCollisionAllPairsUniforms {
  float pointsTextureSize;
  float pointsNumber;
  float collisionStrength;
  float collisionRadius;
  float collisionPadding;
  float maxRadius; // the largest effective radius in the graph: the pair-reject bound
  float alpha;
  float collisionCooling;
} forceCollisionAllPairs;

#define pointsTextureSize forceCollisionAllPairs.pointsTextureSize
#define pointsNumber forceCollisionAllPairs.pointsNumber
#define collisionStrength forceCollisionAllPairs.collisionStrength
#define collisionRadius forceCollisionAllPairs.collisionRadius
#define collisionPadding forceCollisionAllPairs.collisionPadding
#define maxRadius forceCollisionAllPairs.maxRadius
#define alpha forceCollisionAllPairs.alpha
#define collisionCooling forceCollisionAllPairs.collisionCooling
#else
uniform float pointsTextureSize;
uniform float pointsNumber;
uniform float collisionStrength;
uniform float collisionRadius;
uniform float collisionPadding;
uniform float maxRadius;
uniform float alpha;
uniform float collisionCooling;
#endif

vec3 collisionPosition(vec4 value) {
#ifdef SPACE_3D
  return value.rga;
#else
  return vec3(value.rg, 0.0);
#endif
}

out vec4 fragColor;

float effectiveRadius(float size) {
  return (collisionRadius > 0.0 ? collisionRadius : size * 0.5) + collisionPadding;
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);
  int size = int(pointsTextureSize);
  int selfIndex = pointTexel.y * size + pointTexel.x;
  int count = int(pointsNumber);

  if (selfIndex >= count) {
    fragColor = vec4(0.0);
    return;
  }

  if (texelFetch(exitTexture, pointTexel, 0).g > 0.5) {
    fragColor = vec4(0.0);
    return;
  }

  vec3 position = collisionPosition(texelFetch(positionsTexture, pointTexel, 0));
  float selfRadius = effectiveRadius(texelFetch(sizeTexture, pointTexel, 0).r);
  float selfRadius2 = selfRadius * selfRadius;

  float rejectDistance = selfRadius + maxRadius;
  float rejectDistance2 = rejectDistance * rejectDistance;

  vec3 correction = vec3(0.0);
  for (int i = 0; i < count; i += 1) {
    if (i == selfIndex) continue;
    ivec2 texel = ivec2(i % size, i / size);
    vec3 otherPosition = collisionPosition(texelFetch(positionsTexture, texel, 0));
    vec3 distVector = position - otherPosition;
    float dist2 = dot(distVector, distVector);

    if (!(dist2 < rejectDistance2)) continue;

    if (texelFetch(exitTexture, texel, 0).g > 0.5) continue;

    float otherRadius = effectiveRadius(texelFetch(sizeTexture, texel, 0).r);
    float contact = selfRadius + otherRadius;
    if (dist2 >= contact * contact) continue;

    float dist = sqrt(dist2);
    vec3 direction;
    if (dist > 1e-4) {
      direction = distVector / dist;
    } else {

      float angle = float(selfIndex) * 2.399963229728653;
      #ifdef SPACE_3D
      float zDirection = 2.0 * fract(float(selfIndex) * 0.61803398875) - 1.0;
      direction = vec3(vec2(cos(angle), sin(angle)) * sqrt(1.0 - zDirection * zDirection), zDirection);
#else
      direction = vec3(cos(angle), sin(angle), 0.0);
#endif
      dist = 0.0;
    }

    float otherRadius2 = otherRadius * otherRadius;
    float overlap = contact - dist;
    correction += direction * (overlap * otherRadius2 / (selfRadius2 + otherRadius2));
  }

  float cooling = collisionCooling > 0.0 ? pow(max(alpha, 0.0), collisionCooling) : 1.0;
  correction *= collisionStrength * cooling;

  float maxStep = selfRadius;
  float speed = length(correction);
  if (speed > maxStep) correction *= maxStep / speed;

  fragColor = vec4(correction, 0.0);
}
`, Gi = `#version 300 es
precision highp float;

precision highp int;

uniform sampler2D positionsTexture;
uniform sampler2D sizeTexture;
uniform sampler2D exitTexture;

uniform highp sampler2DArray evenSlotsTexture;
uniform highp sampler2DArray oddSlotsTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceCollisionSlotsUniforms {
  float pointsTextureSize;
  float gridSize;
  float cellsPerUnit;
  float slotCount;
  float collisionStrength;
  float collisionRadius;
  float collisionPadding;
  float alpha;
  float collisionCooling;
} forceCollisionSlots;

#define pointsTextureSize forceCollisionSlots.pointsTextureSize
#define gridSize forceCollisionSlots.gridSize
#define cellsPerUnit forceCollisionSlots.cellsPerUnit
#define slotCount forceCollisionSlots.slotCount
#define collisionStrength forceCollisionSlots.collisionStrength
#define collisionRadius forceCollisionSlots.collisionRadius
#define collisionPadding forceCollisionSlots.collisionPadding
#define alpha forceCollisionSlots.alpha
#define collisionCooling forceCollisionSlots.collisionCooling
#else
uniform float pointsTextureSize;
uniform float gridSize;
uniform float cellsPerUnit;
uniform float slotCount;
uniform float collisionStrength;
uniform float collisionRadius;
uniform float collisionPadding;
uniform float alpha;
uniform float collisionCooling;
#endif

// @collision-grid

out vec4 fragColor;

float effectiveRadius(float size) {
  return (collisionRadius > 0.0 ? collisionRadius : size * 0.5) + collisionPadding;
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);
  int size = int(pointsTextureSize);
  int selfIndex = pointTexel.y * size + pointTexel.x;

  if (texelFetch(exitTexture, pointTexel, 0).g > 0.5) {
    fragColor = vec4(0.0);
    return;
  }

  vec3 position = collisionPosition(texelFetch(positionsTexture, pointTexel, 0));
  float selfRadius = effectiveRadius(texelFetch(sizeTexture, pointTexel, 0).r);
  float selfRadius2 = selfRadius * selfRadius;

  int cells = int(gridSize);
  vec3 pointCell = collisionCell(position, cellsPerUnit);

  vec3 correction = vec3(0.0);
  int slots = int(slotCount);

#ifdef SPACE_3D
  const int zRange = 1;
#else
  const int zRange = 0;
#endif
  for (int k = -zRange; k <= zRange; k += 1) {
  for (int j = -1; j <= 1; j += 1) {
    for (int i = -1; i <= 1; i += 1) {
      vec3 logicalCell = pointCell + vec3(i, j, k);
      if ((i != 0 && logicalCell.x == pointCell.x) ||
          (j != 0 && logicalCell.y == pointCell.y) ||
          (k != 0 && logicalCell.z == pointCell.z)) continue;
      ivec2 cell = collisionBucket(logicalCell, gridSize);

      for (int s = 0; s < slots; s += 1) {
        float slotIndex = (s % 2 == 0 ? texelFetch(evenSlotsTexture, ivec3(cell, s / 2), 0).r : texelFetch(oddSlotsTexture, ivec3(cell, s / 2), 0).r);
        if (slotIndex < 0.0) break;

        int other = int(slotIndex);
        if (other == selfIndex) continue;

        ivec2 otherTexel = ivec2(other % size, other / size);
        vec3 otherPosition = collisionPosition(texelFetch(positionsTexture, otherTexel, 0));
        if (any(notEqual(collisionCell(otherPosition, cellsPerUnit), logicalCell))) continue;
        vec3 distVector = position - otherPosition;
        float dist2 = dot(distVector, distVector);

        float otherRadius = effectiveRadius(texelFetch(sizeTexture, otherTexel, 0).r);
        float contact = selfRadius + otherRadius;
        if (dist2 >= contact * contact) continue;

        float dist = sqrt(dist2);
        vec3 direction;
        if (dist > 1e-4) {
          direction = distVector / dist;
        } else {

          float angle = float(selfIndex) * 2.399963229728653;
          #ifdef SPACE_3D
      float zDirection = 2.0 * fract(float(selfIndex) * 0.61803398875) - 1.0;
      direction = vec3(vec2(cos(angle), sin(angle)) * sqrt(1.0 - zDirection * zDirection), zDirection);
#else
      direction = vec3(cos(angle), sin(angle), 0.0);
#endif
          dist = 0.0;
        }

        float otherRadius2 = otherRadius * otherRadius;
        float overlap = contact - dist;
        correction += direction * (overlap * otherRadius2 / (selfRadius2 + otherRadius2));
      }
    }
  }

  }

  float cooling = collisionCooling > 0.0 ? pow(max(alpha, 0.0), collisionCooling) : 1.0;
  correction *= collisionStrength * cooling;

  float maxStep = selfRadius;
  float speed = length(correction);
  if (speed > maxStep) correction *= maxStep / speed;

  fragColor = vec4(correction, 0.0);
}
`, Hi = `#version 300 es
precision highp float;

uniform sampler2D positionsTexture;

uniform highp sampler2DArray previousSlot;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform buildNearFieldSlotsUniforms {
  float pointsTextureSize;
  float levelGridSize;
  float cellsPerUnit;
  float hasPreviousSlot;
  float randomSeed;
  float previousLayer;
} buildNearFieldSlots;

#define pointsTextureSize buildNearFieldSlots.pointsTextureSize
#define levelGridSize buildNearFieldSlots.levelGridSize
#define cellsPerUnit buildNearFieldSlots.cellsPerUnit
#define hasPreviousSlot buildNearFieldSlots.hasPreviousSlot
#define randomSeed buildNearFieldSlots.randomSeed
#define previousLayer buildNearFieldSlots.previousLayer
#else
uniform float pointsTextureSize;
uniform float levelGridSize;
uniform float cellsPerUnit;
uniform float hasPreviousSlot;
uniform float randomSeed;
uniform float previousLayer;
#endif

// @collision-grid

in vec2 pointIndices;

out vec2 slotData; // [point index, hash]

void main() {
  ivec2 pointTexel = ivec2(pointIndices);

  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) {
    slotData = vec2(-1.0, 1.0);
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 1.0;
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  float index = pointIndices.y * pointsTextureSize + pointIndices.x;

  uint h = uint(index) ^ floatBitsToUint(randomSeed);
  h ^= h >> 16u;
  h *= 0x7feb352du;
  h ^= h >> 15u;
  h *= 0x846ca68bu;
  h ^= h >> 16u;

  float hashValue = (float(h >> 8u) + 0.5) / 16777216.0;
  hashValue = 0.001 + hashValue * 0.998;

  int gridSize = int(levelGridSize);
  ivec2 cell = collisionBucket(collisionCell(collisionPosition(pointPosition), cellsPerUnit), levelGridSize);

  if (hasPreviousSlot > 0.5) {
    vec2 previous = texelFetch(previousSlot, ivec3(cell, int(previousLayer)), 0).rg;

    if (previous.x < 0.0 || hashValue <= previous.y) {
      slotData = vec2(-1.0, 1.0);
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      gl_PointSize = 1.0;
      return;
    }
  }

  slotData = vec2(index, hashValue);
  vec2 ndc = 2.0 * (vec2(cell) + 0.5) / levelGridSize - 1.0;

  gl_Position = vec4(ndc, hashValue * 2.0 - 1.0, 1.0);
  gl_PointSize = 1.0;
}
`, qi = "// @collision-grid", Xi = (
  /* glsl */
  `
vec3 collisionCell(vec3 positionValue, float cellScale) {
#ifndef SPACE_3D
  positionValue.z = 0.0;
#endif
  return floor(positionValue * cellScale);
}
ivec2 collisionBucket(vec3 logicalCell, float bucketWidth) {
  uvec3 bits = floatBitsToUint(logicalCell);
  if (logicalCell.x == 0.0) bits.x = 0u;
  if (logicalCell.y == 0.0) bits.y = 0u;
  if (logicalCell.z == 0.0) bits.z = 0u;
  uint hashValue = bits.x * 73856093u ^ bits.y * 19349663u ^ bits.z * 83492791u;
  hashValue ^= hashValue >> 16u;
  hashValue *= 0x7feb352du;
  hashValue ^= hashValue >> 15u;
  hashValue *= 0x846ca68bu;
  hashValue ^= hashValue >> 16u;
  uint maskValue = uint(bucketWidth) - 1u;
  return ivec2(hashValue & maskValue, (hashValue / uint(bucketWidth)) & maskValue);
}
vec3 collisionPosition(vec4 value) {
#ifdef SPACE_3D
  return value.rga;
#else
  return vec3(value.rg, 0.0);
#endif
}
`
);
function dt(h) {
  return h.replace(qi, Xi);
}
const He = `#version 300 es
precision highp float;

in vec2 slotData;
out vec4 fragColor;

void main() {
  fragColor = vec4(slotData, 0.0, 0.0);
}
`, ji = (h) => h <= 16384 ? 32 : h <= 65536 ? 16 : 8, Zi = 4096, oe = 2;
class Yi extends Y {
  constructor() {
    super(...arguments), this.slotCount = 0, this.slotArrays = [], this.programsSpaceDimensions = 2, this.peelTargets = [], this.gridSize = 0, this.cellSize = 0, this.maxRadius = 0;
  }
  get resolvedSizeTexture() {
    if (!(!this.sizeTexture || this.sizeTexture.destroyed))
      return this.sizeTexture;
  }
  get usesAllPairs() {
    return (this.data.pointsNumber ?? 0) <= Zi;
  }
  create() {
    var d;
    const { device: e, store: t, data: i, config: n } = this;
    if (!t.pointsTextureSize || i.pointsNumber === void 0) return;
    let o = n.pointDefaultSize ?? E.pointDefaultSize;
    if (i.pointSizes && i.pointsNumber !== void 0)
      for (let u = 0; u < i.pointsNumber; u++) o = Math.max(o, i.getResolvedPointSize(u));
    const r = n.simulationCollisionRadius ?? 0, a = n.simulationCollisionPadding ?? 0;
    this.maxRadius = (r > 0 ? r : o * 0.5) + a, this.usesAllPairs ? (this.destroySlotTargets(), this.gridSize = 0, this.cellSize = 0) : (this.gridSize = Math.min(1024, Math.max(64, Math.pow(2, Math.ceil(Math.log2(Math.sqrt(i.pointsNumber * 2)))))), this.cellSize = Math.max(this.maxRadius * 2, 8), this.createSlotTargets());
    const l = new Float32Array(t.pointsTextureSize * t.pointsTextureSize * 4);
    for (let u = 0; u < i.pointsNumber; u++)
      l[u * 4] = i.getResolvedPointSize(u);
    (!this.sizeTexture || this.sizeTexture.destroyed || this.sizeTexture.width !== t.pointsTextureSize || this.sizeTexture.height !== t.pointsTextureSize) && (this.sizeTexture && !this.sizeTexture.destroyed && this.sizeTexture.destroy(), this.sizeTexture = e.createTexture({
      width: t.pointsTextureSize,
      height: t.pointsTextureSize,
      format: "rgba32float",
      usage: S.SAMPLE | S.COPY_DST
    })), this.sizeTexture.copyImageData({
      data: l,
      bytesPerRow: C("rgba32float", t.pointsTextureSize),
      mipLevel: 0,
      x: 0,
      y: 0
    }), (!this.pointIndices || this.previousPointsTextureSize !== t.pointsTextureSize) && (this.pointIndices && !this.pointIndices.destroyed && this.pointIndices.destroy(), this.pointIndices = e.createBuffer({
      data: be(t.pointsTextureSize),
      usage: P.VERTEX | P.COPY_DST
    }), (d = this.peelCommand) == null || d.setAttributes({
      pointIndices: this.pointIndices
    })), this.previousPointsTextureSize = t.pointsTextureSize, this.previousSpaceSize = t.adjustedSpaceSize;
  }
  initPrograms() {
    var s, o, r;
    const { device: e, store: t, data: i } = this;
    if (!i.pointsNumber || !t.pointsTextureSize) return;
    const n = t.is3D ? 3 : 2;
    n !== this.programsSpaceDimensions && ((s = this.peelCommand) == null || s.destroy(), (o = this.forceSlotsCommand) == null || o.destroy(), (r = this.forceAllPairsCommand) == null || r.destroy(), this.peelCommand = void 0, this.forceSlotsCommand = void 0, this.forceAllPairsCommand = void 0, this.programsSpaceDimensions = n), this.vertexCoordBuffer || (this.vertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.forceAllPairsUniformStore || (this.forceAllPairsUniformStore = new z(e, {
      forceCollisionAllPairsUniforms: {
        uniformTypes: {
          pointsTextureSize: "f32",
          pointsNumber: "f32",
          collisionStrength: "f32",
          collisionRadius: "f32",
          collisionPadding: "f32",
          maxRadius: "f32",
          alpha: "f32",
          collisionCooling: "f32"
        }
      }
    })), this.forceAllPairsCommand || (this.forceAllPairsCommand = new D(e, {
      fs: Wi,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.vertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...t.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        forceCollisionAllPairsUniforms: this.forceAllPairsUniformStore.getManagedUniformBuffer("forceCollisionAllPairsUniforms")
      },
      parameters: T
    })), this.peelUniformStore || (this.peelUniformStore = new z(e, {
      buildNearFieldSlotsUniforms: {
        uniformTypes: {
          pointsTextureSize: "f32",
          levelGridSize: "f32",
          cellsPerUnit: "f32",
          hasPreviousSlot: "f32",
          randomSeed: "f32",
          previousLayer: "f32"
        }
      }
    })), this.peelCommand || (this.peelCommand = new D(e, {
      fs: He,
      vs: dt(Hi),
      topology: "point-list",
      vertexCount: i.pointsNumber,
      attributes: {
        ...this.pointIndices && { pointIndices: this.pointIndices }
      },
      bufferLayout: [
        { name: "pointIndices", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...t.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        buildNearFieldSlotsUniforms: this.peelUniformStore.getManagedUniformBuffer("buildNearFieldSlotsUniforms")
      },
      parameters: {
        ...T,
        blend: !1,
        depthWriteEnabled: !0,
        depthCompare: "less"
      }
    })), this.forceSlotsUniformStore || (this.forceSlotsUniformStore = new z(e, {
      forceCollisionSlotsUniforms: {
        uniformTypes: {
          pointsTextureSize: "f32",
          gridSize: "f32",
          cellsPerUnit: "f32",
          slotCount: "f32",
          collisionStrength: "f32",
          collisionRadius: "f32",
          collisionPadding: "f32",
          alpha: "f32",
          collisionCooling: "f32"
        }
      }
    })), this.forceSlotsCommand || (this.forceSlotsCommand = new D(e, {
      fs: dt(Gi),
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.vertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...t.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        forceCollisionSlotsUniforms: this.forceSlotsUniformStore.getManagedUniformBuffer("forceCollisionSlotsUniforms")
      },
      parameters: T
    }));
  }
  run() {
    const { store: e, data: t, points: i } = this;
    i && t.pointsNumber !== void 0 && (!i.previousPositionTexture || i.previousPositionTexture.destroyed || !i.exitTexture || i.exitTexture.destroyed || !i.velocityFbo || i.velocityFbo.destroyed || !this.sizeTexture || this.sizeTexture.destroyed || e.pointsTextureSize !== this.previousPointsTextureSize || e.adjustedSpaceSize !== this.previousSpaceSize || (this.usesAllPairs ? this.drawAllPairs() : this.drawSlots()));
  }
  destroy() {
    var e, t, i, n, s, o;
    (e = this.peelCommand) == null || e.destroy(), this.peelCommand = void 0, (t = this.forceSlotsCommand) == null || t.destroy(), this.forceSlotsCommand = void 0, (i = this.forceAllPairsCommand) == null || i.destroy(), this.forceAllPairsCommand = void 0, this.destroySlotTargets(), this.sizeTexture && !this.sizeTexture.destroyed && this.sizeTexture.destroy(), this.sizeTexture = void 0, (n = this.peelUniformStore) == null || n.destroy(), this.peelUniformStore = void 0, (s = this.forceSlotsUniformStore) == null || s.destroy(), this.forceSlotsUniformStore = void 0, (o = this.forceAllPairsUniformStore) == null || o.destroy(), this.forceAllPairsUniformStore = void 0, this.pointIndices && !this.pointIndices.destroyed && this.pointIndices.destroy(), this.pointIndices = void 0, this.vertexCoordBuffer && !this.vertexCoordBuffer.destroyed && this.vertexCoordBuffer.destroy(), this.vertexCoordBuffer = void 0;
  }
  drawAllPairs() {
    const { device: e, store: t, data: i, points: n, config: s } = this;
    if (!n || !n.previousPositionTexture || !n.exitTexture || !n.velocityFbo || !this.sizeTexture || !this.forceAllPairsCommand || !this.forceAllPairsUniformStore || !i.pointsNumber) return;
    this.forceAllPairsUniformStore.setUniforms({
      forceCollisionAllPairsUniforms: {
        pointsTextureSize: t.pointsTextureSize ?? 0,
        pointsNumber: i.pointsNumber,
        collisionStrength: s.simulationCollision ?? 0,
        collisionRadius: s.simulationCollisionRadius ?? 0,
        collisionPadding: s.simulationCollisionPadding ?? 0,
        maxRadius: this.maxRadius,
        alpha: t.alpha,
        collisionCooling: s.simulationCollisionCooling ?? 0
      }
    }), this.forceAllPairsCommand.setBindings({
      positionsTexture: n.previousPositionTexture,
      sizeTexture: this.sizeTexture,
      exitTexture: n.exitTexture
    });
    const o = e.beginRenderPass({
      framebuffer: n.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.forceAllPairsCommand.draw(o), o.end();
  }
  drawSlots() {
    const { device: e, store: t, data: i, points: n, config: s } = this;
    if (!n || !n.previousPositionTexture || !n.exitTexture || !n.velocityFbo || !this.sizeTexture || !this.peelCommand || !this.peelUniformStore || !this.forceSlotsCommand || !this.forceSlotsUniformStore || !this.pointIndices || !i.pointsNumber || this.peelTargets.length !== this.slotCount || this.slotArrays.length !== oe || !this.gridSize || !this.slotCount) return;
    const o = t.getRandomFloat(0, 1), r = 1 / this.cellSize;
    this.peelCommand.setVertexCount(i.pointsNumber);
    for (let l = 0; l < this.slotCount; l += 1) {
      const c = this.peelTargets[l], d = this.slotArrays[(l + 1) % oe];
      if (!c || c.destroyed || !d || d.destroyed) continue;
      this.peelUniformStore.setUniforms({
        buildNearFieldSlotsUniforms: {
          pointsTextureSize: t.pointsTextureSize ?? 0,
          levelGridSize: this.gridSize,
          cellsPerUnit: r,
          hasPreviousSlot: l === 0 ? 0 : 1,
          randomSeed: o,
          previousLayer: Math.max(0, Math.floor((l - 1) / oe))
        }
      }), this.peelCommand.setBindings({
        positionsTexture: n.previousPositionTexture,
        exitTexture: n.exitTexture,
        previousSlot: d
      });
      const u = e.beginRenderPass({
        framebuffer: c,
        clearColor: [-1, 1, 0, 0],
        clearDepth: 1
      });
      this.peelCommand.draw(u), u.end();
    }
    this.forceSlotsUniformStore.setUniforms({
      forceCollisionSlotsUniforms: {
        pointsTextureSize: t.pointsTextureSize ?? 0,
        gridSize: this.gridSize,
        cellsPerUnit: r,
        slotCount: this.slotCount,
        collisionStrength: s.simulationCollision ?? 0,
        collisionRadius: s.simulationCollisionRadius ?? 0,
        collisionPadding: s.simulationCollisionPadding ?? 0,
        alpha: t.alpha,
        collisionCooling: s.simulationCollisionCooling ?? 0
      }
    }), this.forceSlotsCommand.setBindings({
      positionsTexture: n.previousPositionTexture,
      sizeTexture: this.sizeTexture,
      exitTexture: n.exitTexture,
      evenSlotsTexture: this.slotArrays[0],
      oddSlotsTexture: this.slotArrays[1]
    });
    const a = e.beginRenderPass({
      framebuffer: n.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.forceSlotsCommand.draw(a), a.end();
  }
  createSlotTargets() {
    var t;
    const e = ji(this.data.pointsNumber ?? 0);
    if (!(this.slotCount === e && ((t = this.slotArrays[0]) == null ? void 0 : t.width) === this.gridSize)) {
      this.destroySlotTargets(), this.slotCount = e;
      for (let i = 0; i < oe; i++)
        this.slotArrays.push(this.device.createTexture({
          dimension: "2d-array",
          width: this.gridSize,
          height: this.gridSize,
          depth: Math.ceil(e / oe),
          format: "rg32float",
          usage: S.SAMPLE | S.RENDER
        }));
      this.slotDepth = this.device.createTexture({
        width: this.gridSize,
        height: this.gridSize,
        format: "depth24plus",
        usage: S.RENDER
      });
      for (let i = 0; i < e; i++)
        this.peelTargets.push(this.device.createFramebuffer({
          width: this.gridSize,
          height: this.gridSize,
          colorAttachments: [this.slotArrays[i % oe].createView({ baseArrayLayer: Math.floor(i / oe), arrayLayerCount: 1, mipLevelCount: 1 })],
          depthStencilAttachment: this.slotDepth
        }));
    }
  }
  destroySlotTargets() {
    var e;
    for (const t of this.peelTargets) t.destroy();
    this.peelTargets = [];
    for (const t of this.slotArrays) t.destroy();
    this.slotArrays = [], (e = this.slotDepth) == null || e.destroy(), this.slotDepth = void 0, this.slotCount = 0;
  }
}
const Ki = `#version 300 es
precision highp float;

uniform sampler2D positionsTexture;
uniform sampler2D attractorTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceAttractorUniforms {
  float alpha;
  float attractorCoefficient;
} forceAttractor;

#define alpha forceAttractor.alpha
#define attractorCoefficient forceAttractor.attractorCoefficient
#else
uniform float alpha;
uniform float attractorCoefficient;
#endif

out vec4 fragColor;

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec4 attractor = texelFetch(attractorTexture, pointTexel, 0);
  vec4 velocity = vec4(0.0);

  if (attractor.a != 0.0) {
#ifdef SPACE_3D
    vec3 delta = attractor.xyz - vec3(pointPosition.xy, pointPosition.a);
    velocity.rgb = delta * (alpha * attractorCoefficient * attractor.a);
#else
    vec2 delta = attractor.xy - pointPosition.xy;
    velocity.rg = delta * (alpha * attractorCoefficient * attractor.a);
#endif
  }

  fragColor = velocity;
}
`;
class $i extends Y {
  constructor() {
    super(...arguments), this.hasTargets = !1, this.programsSpaceDimensions = 2;
  }
  /** True when the current data gives at least one point an attractor, so `run()` has work to do. */
  get isActive() {
    return this.data.pointAttractors !== void 0 && this.hasTargets;
  }
  create() {
    const { device: e, store: t, data: i } = this, { pointsTextureSize: n } = t, { pointsNumber: s, pointAttractors: o, pointAttractorStrength: r } = i;
    if (this.hasTargets = !1, s === void 0 || !n || o === void 0) return;
    const a = new Float32Array(n * n * 4);
    for (let c = 0; c < s; ++c) {
      const d = o[c * i.inputPointAttractorDimensions], u = o[c * i.inputPointAttractorDimensions + 1], f = i.inputPointAttractorDimensions === 3 ? o[c * 3 + 2] : 0;
      if (!Number.isFinite(d) || !Number.isFinite(u) || !Number.isFinite(f)) continue;
      this.hasTargets = !0;
      const p = r == null ? void 0 : r[c];
      a[c * 4 + 0] = d, a[c * 4 + 1] = u, a[c * 4 + 2] = f, a[c * 4 + 3] = Number.isFinite(p) ? p : 1;
    }
    const l = this.previousPointsTextureSize !== n;
    (!this.attractorTexture || this.attractorTexture.destroyed || l) && (this.attractorTexture && !this.attractorTexture.destroyed && this.attractorTexture.destroy(), this.attractorTexture = e.createTexture({
      width: n,
      height: n,
      format: "rgba32float",
      usage: S.SAMPLE | S.COPY_DST
    })), this.attractorTexture.copyImageData({
      data: a,
      bytesPerRow: C("rgba32float", n),
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.previousPointsTextureSize = n;
  }
  initPrograms() {
    var n;
    const { device: e, points: t, store: i } = this;
    !t || !i.pointsTextureSize || (this.vertexCoordBuffer || (this.vertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.uniformStore || (this.uniformStore = new z(e, {
      forceAttractorUniforms: {
        uniformTypes: {
          alpha: "f32",
          attractorCoefficient: "f32"
        }
      }
    })), this.programsSpaceDimensions !== i.spaceDimensions && ((n = this.runCommand) == null || n.destroy(), this.runCommand = void 0, this.programsSpaceDimensions = i.spaceDimensions), this.runCommand || (this.runCommand = new D(e, {
      fs: Ki,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.vertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        SPACE_3D: i.is3D
      },
      bindings: {
        forceAttractorUniforms: this.uniformStore.getManagedUniformBuffer("forceAttractorUniforms")
      },
      parameters: T
    })));
  }
  run() {
    const { device: e, points: t, store: i } = this;
    if (!t || !this.isActive || !this.runCommand || !this.uniformStore || !this.attractorTexture || this.attractorTexture.destroyed || !t.previousPositionTexture || t.previousPositionTexture.destroyed || !t.velocityFbo || t.velocityFbo.destroyed) return;
    this.uniformStore.setUniforms({
      forceAttractorUniforms: {
        alpha: i.alpha,
        attractorCoefficient: this.config.simulationAttractor
      }
    }), this.runCommand.setBindings({
      positionsTexture: t.previousPositionTexture,
      attractorTexture: this.attractorTexture
    });
    const n = e.beginRenderPass({
      framebuffer: t.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.runCommand.draw(n), n.end();
  }
  /**
   * Destruction order matters
   * Models -> Framebuffers -> Textures -> UniformStores -> Buffers
   */
  destroy() {
    var e, t;
    (e = this.runCommand) == null || e.destroy(), this.runCommand = void 0, this.attractorTexture && !this.attractorTexture.destroyed && this.attractorTexture.destroy(), this.attractorTexture = void 0, this.previousPointsTextureSize = void 0, this.hasTargets = !1, (t = this.uniformStore) == null || t.destroy(), this.uniformStore = void 0, this.vertexCoordBuffer && !this.vertexCoordBuffer.destroyed && this.vertexCoordBuffer.destroy(), this.vertexCoordBuffer = void 0;
  }
}
const Qi = `#version 300 es
precision highp float;

uniform sampler2D positionsTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceGravityUniforms {
  float gravity;
  float spaceSize;
  float alpha;
} forceGravity;

#define gravity forceGravity.gravity
#define spaceSize forceGravity.spaceSize
#define alpha forceGravity.alpha
#else
uniform float gravity;
uniform float spaceSize;
uniform float alpha;
#endif

out vec4 fragColor;

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);

  vec4 velocity = vec4(0.0);

  #ifdef SPACE_3D
  // 3D: z lives in the position alpha channel; z velocity goes to the blue channel.
  vec3 centerPosition = vec3(spaceSize * 0.5);
  vec3 position = vec3(pointPosition.rg, pointPosition.a);
  vec3 distVector = centerPosition - position;
  float dist = length(distVector);
  if (dist > 0.0) {
    float additionalVelocity = alpha * gravity * dist * 0.1;
    velocity.rgb += additionalVelocity * (distVector / dist);
  }
  #else
  vec2 centerPosition = vec2(spaceSize * 0.5);
  vec2 distVector = centerPosition - pointPosition.rg;
  float dist = sqrt(dot(distVector, distVector));
  if (dist > 0.0) {
    float angle = atan(distVector.y, distVector.x);
    float additionalVelocity = alpha * gravity * dist * 0.1;
    velocity.rg += additionalVelocity * vec2(cos(angle), sin(angle));
  }
  #endif

  fragColor = velocity;
}`;
class Ji extends Y {
  constructor() {
    super(...arguments), this.programsSpaceDimensions = 2;
  }
  initPrograms() {
    const { device: e, points: t, store: i } = this;
    !t || !i.pointsTextureSize || (this.programsSpaceDimensions !== i.spaceDimensions && (this.programsSpaceDimensions = i.spaceDimensions, this.runCommand && (this.runCommand.destroy(), this.runCommand = void 0)), this.vertexCoordBuffer || (this.vertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.uniformStore || (this.uniformStore = new z(e, {
      forceGravityUniforms: {
        uniformTypes: {
          gravity: "f32",
          spaceSize: "f32",
          alpha: "f32"
        }
      }
    })), this.runCommand || (this.runCommand = new D(e, {
      fs: Qi,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.vertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...i.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        forceGravityUniforms: this.uniformStore.getManagedUniformBuffer("forceGravityUniforms")
        // All texture bindings will be set dynamically in run() method
      },
      parameters: T
    })));
  }
  run() {
    const { device: e, points: t, store: i } = this;
    if (!t || !this.runCommand || !this.uniformStore || !t.previousPositionTexture || t.previousPositionTexture.destroyed || !t.velocityFbo || t.velocityFbo.destroyed) return;
    this.uniformStore.setUniforms({
      forceGravityUniforms: {
        gravity: this.config.simulationGravity,
        spaceSize: i.adjustedSpaceSize,
        alpha: i.alpha
      }
    }), this.runCommand.setBindings({
      positionsTexture: t.previousPositionTexture
    });
    const n = e.beginRenderPass({
      framebuffer: t.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.runCommand.draw(n), n.end();
  }
  /**
   * Destruction order matters
   * Models -> Framebuffers -> Textures -> UniformStores -> Buffers
   */
  destroy() {
    var e, t;
    (e = this.runCommand) == null || e.destroy(), this.runCommand = void 0, (t = this.uniformStore) == null || t.destroy(), this.uniformStore = void 0, this.vertexCoordBuffer && !this.vertexCoordBuffer.destroyed && this.vertexCoordBuffer.destroy(), this.vertexCoordBuffer = void 0;
  }
}
function en(h) {
  return `#version 300 es
precision highp float;

uniform sampler2D positionsTexture;
uniform sampler2D exitTexture;
uniform sampler2D linkInfoTexture; // Texture storing first link indices and amount
uniform sampler2D linkNeighborAndSpringTexture; // Neighbor texel in RG, bias and strength in BA
uniform sampler2D linkRandomDistanceTexture;
// Resolved point sizes (r channel), laid out like the positions texture. Only
// read while useCollisionRadii is set; otherwise a placeholder is bound.
uniform sampler2D sizeTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceLinkUniforms {
  float linkSpring;
  float linkDistance;
  vec2 linkDistRandomVariationRange;
  float linksTextureSize;
  float alpha;
  float collisionRadius;   // > 0: one fixed radius for every point; 0: size / 2
  float collisionPadding;
  float useCollisionRadii; // 1 while collision is on: rest length >= contact distance
} forceLink;

#define linkSpring forceLink.linkSpring
#define linkDistance forceLink.linkDistance
#define linkDistRandomVariationRange forceLink.linkDistRandomVariationRange
#define linksTextureSize forceLink.linksTextureSize
#define alpha forceLink.alpha
#define collisionRadius forceLink.collisionRadius
#define collisionPadding forceLink.collisionPadding
#define useCollisionRadii forceLink.useCollisionRadii
#else
uniform float linkSpring;
uniform float linkDistance;
uniform vec2 linkDistRandomVariationRange;
uniform float linksTextureSize;
uniform float alpha;
uniform float collisionRadius;
uniform float collisionPadding;
uniform float useCollisionRadii;
#endif

out vec4 fragColor;

const float MAX_LINKS = ${h}.0;

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec4 velocity = vec4(0.0);

  // This point's collision radius, for the rest-length floor below.
  float selfRadius = 0.0;
  if (useCollisionRadii > 0.5) {
    float selfSize = texelFetch(sizeTexture, pointTexel, 0).r;
    selfRadius = (collisionRadius > 0.0 ? collisionRadius : selfSize * 0.5) + collisionPadding;
  }

  vec4 linkInfo = texelFetch(linkInfoTexture, pointTexel, 0);
  float iCount = linkInfo.r;
  float jCount = linkInfo.g;
  float linkAmount = linkInfo.b;
  if (linkAmount > 0.0) {
    for (float i = 0.0; i < min(linkAmount, MAX_LINKS); i += 1.0) {
      if (i < linkAmount) {
        if (iCount >= linksTextureSize) {
          iCount = 0.0;
          jCount += 1.0;
        }
        ivec2 linkTexel = ivec2(iCount, jCount);
        vec4 neighborAndSpring = texelFetch(linkNeighborAndSpringTexture, linkTexel, 0);
        float randomMinDistance = texelFetch(linkRandomDistanceTexture, linkTexel, 0).r;
        float bias = neighborAndSpring.b;
        float strength = neighborAndSpring.a;
        float randomMinLinkDist = randomMinDistance * (linkDistRandomVariationRange.g - linkDistRandomVariationRange.r) + linkDistRandomVariationRange.r;
        randomMinLinkDist *= linkDistance;

        iCount += 1.0;

        ivec2 connectedTexel = ivec2(neighborAndSpring.rg);

        // Skip a link to an absent point — its position would poison the spring
        // force. (exit.G = current absence)
        vec4 connectedExit = texelFetch(exitTexture, connectedTexel, 0);
        if (connectedExit.g > 0.5) {
          continue;
        }

        // While collision is on, a spring must never ask for less than the
        // contact distance: a rest length inside the two radii pulls the pair
        // into overlap every tick, and the two forces settle wherever they
        // balance — a guaranteed partial overlap. Lifting the rest length to the
        // contact distance removes the fight instead of relying on collision to
        // win it; collision then only cleans up transients.
        if (useCollisionRadii > 0.5) {
          float otherSize = texelFetch(sizeTexture, connectedTexel, 0).r;
          float otherRadius = (collisionRadius > 0.0 ? collisionRadius : otherSize * 0.5) + collisionPadding;
          randomMinLinkDist = max(randomMinLinkDist, selfRadius + otherRadius);
        }

        vec4 connectedPointPosition = texelFetch(positionsTexture, connectedTexel, 0);
        float x = connectedPointPosition.x - (pointPosition.x + velocity.x);
        float y = connectedPointPosition.y - (pointPosition.y + velocity.y);
        #ifdef SPACE_3D
        // z lives in the position alpha channel; z velocity accumulates in the blue channel.
        float z = connectedPointPosition.a - (pointPosition.a + velocity.b);
        float l = sqrt(x * x + y * y + z * z);
        #else
        float l = sqrt(x * x + y * y);
        #endif

        // Apply the link force
        l = max(l, randomMinLinkDist * 0.99);
        l = (l - randomMinLinkDist) / l;
        l *= linkSpring * alpha;
        l *= strength;
        l *= bias;
        x *= l;
        y *= l;
        velocity.x += x;
        velocity.y += y;
        #ifdef SPACE_3D
        z *= l;
        velocity.b += z;
        #endif
      }
    }
  }

  fragColor = vec4(velocity.rg, velocity.b, 0.0);
}
  `;
}
var qe = /* @__PURE__ */ ((h) => (h.OUTGOING = "outgoing", h.INCOMING = "incoming", h))(qe || {});
class ht extends Y {
  constructor() {
    super(...arguments), this.linkFirstIndicesAndAmount = new Float32Array(), this.maxPointDegree = 0, this.programsSpaceDimensions = 2;
  }
  create(e) {
    var u, f, p, m;
    const { device: t, store: { pointsTextureSize: i, linksTextureSize: n }, data: s } = this;
    if (!i || !n) return;
    this.linkFirstIndicesAndAmount = new Float32Array(i * i * 4);
    const o = n * n, r = new Float32Array(o * 4), a = new Float32Array(o), l = e === "incoming" ? s.linksBySource : s.linksByTarget;
    if (this.maxPointDegree = 0, l) {
      const { offsets: g, neighbors: v, linkIndices: x } = l;
      for (let k = 0; k < g.length - 1; k++) {
        const b = g[k], I = g[k + 1], A = I - b;
        if (A !== 0) {
          this.linkFirstIndicesAndAmount[k * 4 + 0] = b % n, this.linkFirstIndicesAndAmount[k * 4 + 1] = Math.floor(b / n), this.linkFirstIndicesAndAmount[k * 4 + 2] = A;
          for (let w = b; w < I; w++) {
            const R = v[w], _ = x[w], O = w * 4;
            r[O] = R % i, r[O + 1] = Math.floor(R / i);
            const V = ((u = s.degree) == null ? void 0 : u[R]) ?? 0, K = ((f = s.degree) == null ? void 0 : f[k]) ?? 0, $ = V + K, ne = $ !== 0 ? V / $ : 0.5, se = Math.min(V, K);
            let H = (p = s.linkStrength) == null ? void 0 : p[_];
            (H === void 0 || !Number.isFinite(H) || H < 0) && (H = 1 / Math.max(se, 1)), r[O + 2] = ne, r[O + 3] = Math.sqrt(H), a[w] = this.store.getRandomFloat(0, 1);
          }
          this.maxPointDegree = Math.max(this.maxPointDegree, A);
        }
      }
    }
    const c = !this.linkFirstIndicesAndAmountTexture || this.linkFirstIndicesAndAmountTexture.width !== i || this.linkFirstIndicesAndAmountTexture.height !== i, d = !this.neighborAndSpringTexture || !this.randomDistanceTexture || this.neighborAndSpringTexture.destroyed || this.neighborAndSpringTexture.width !== n || this.neighborAndSpringTexture.height !== n || this.randomDistanceTexture.destroyed;
    c && (this.linkFirstIndicesAndAmountTexture && !this.linkFirstIndicesAndAmountTexture.destroyed && this.linkFirstIndicesAndAmountTexture.destroy(), this.linkFirstIndicesAndAmountTexture = t.createTexture({
      width: i,
      height: i,
      format: "rgba32float",
      usage: S.SAMPLE | S.COPY_DST
    })), this.linkFirstIndicesAndAmountTexture.copyImageData({
      data: this.linkFirstIndicesAndAmount,
      bytesPerRow: C("rgba32float", i),
      mipLevel: 0,
      x: 0,
      y: 0
    }), d && (this.neighborAndSpringTexture && !this.neighborAndSpringTexture.destroyed && this.neighborAndSpringTexture.destroy(), this.randomDistanceTexture && !this.randomDistanceTexture.destroyed && this.randomDistanceTexture.destroy(), this.neighborAndSpringTexture = t.createTexture({
      width: n,
      height: n,
      format: "rgba32float",
      usage: S.SAMPLE | S.COPY_DST
    }), this.randomDistanceTexture = t.createTexture({
      width: n,
      height: n,
      format: "r32float",
      usage: S.SAMPLE | S.COPY_DST
    })), this.neighborAndSpringTexture.copyImageData({
      data: r,
      bytesPerRow: C("rgba32float", n),
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.randomDistanceTexture.copyImageData({
      data: a,
      bytesPerRow: C("r32float", n),
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.previousMaxPointDegree !== void 0 && this.previousMaxPointDegree !== this.maxPointDegree && ((m = this.runCommand) == null || m.destroy(), this.runCommand = void 0), this.previousMaxPointDegree = this.maxPointDegree, this.previousPointsTextureSize = i, this.previousLinksTextureSize = n;
  }
  initPrograms() {
    const { device: e, store: t, points: i } = this;
    !i || !t.pointsTextureSize || !t.linksTextureSize || !this.linkFirstIndicesAndAmountTexture || !this.neighborAndSpringTexture || !this.randomDistanceTexture || (this.programsSpaceDimensions !== t.spaceDimensions && (this.programsSpaceDimensions = t.spaceDimensions, this.runCommand && (this.runCommand.destroy(), this.runCommand = void 0)), this.vertexCoordBuffer || (this.vertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.uniformStore || (this.uniformStore = new z(e, {
      forceLinkUniforms: {
        uniformTypes: {
          linkSpring: "f32",
          linkDistance: "f32",
          linkDistRandomVariationRange: "vec2<f32>",
          linksTextureSize: "f32",
          alpha: "f32",
          collisionRadius: "f32",
          collisionPadding: "f32",
          useCollisionRadii: "f32"
        }
      }
    })), this.runCommand || (this.runCommand = new D(e, {
      fs: en(this.maxPointDegree),
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.vertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...t.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        forceLinkUniforms: this.uniformStore.getManagedUniformBuffer("forceLinkUniforms")
        // All texture bindings will be set dynamically in run() method
      },
      parameters: T
    })));
  }
  /**
   * Runs one spring pass into the velocity texture.
   *
   * @param collisionSizeTexture - The collision force's resolved-size texture.
   *   When given (collision is on), each spring's rest length is floored at the
   *   two endpoints' contact distance so the spring never demands overlap.
   */
  run(e) {
    const { device: t, store: i, points: n, config: s } = this;
    if (!n || !this.runCommand || !this.uniformStore || !n.previousPositionTexture || n.previousPositionTexture.destroyed || !n.exitTexture || n.exitTexture.destroyed || !this.linkFirstIndicesAndAmountTexture || !this.neighborAndSpringTexture || !this.randomDistanceTexture || !n.velocityFbo || n.velocityFbo.destroyed || i.pointsTextureSize !== this.previousPointsTextureSize || i.linksTextureSize !== this.previousLinksTextureSize)
      return;
    const o = (s.simulationCollision ?? 0) > 0 && e !== void 0 && !e.destroyed;
    this.uniformStore.setUniforms({
      forceLinkUniforms: {
        linkSpring: s.simulationLinkSpring,
        linkDistance: s.simulationLinkDistance,
        linkDistRandomVariationRange: L(s.simulationLinkDistRandomVariationRange, [0, 0]),
        linksTextureSize: i.linksTextureSize,
        alpha: i.alpha,
        collisionRadius: s.simulationCollisionRadius ?? 0,
        collisionPadding: s.simulationCollisionPadding ?? 0,
        useCollisionRadii: o ? 1 : 0
      }
    }), this.runCommand.setBindings({
      positionsTexture: n.previousPositionTexture,
      exitTexture: n.exitTexture,
      linkInfoTexture: this.linkFirstIndicesAndAmountTexture,
      linkNeighborAndSpringTexture: this.neighborAndSpringTexture,
      linkRandomDistanceTexture: this.randomDistanceTexture,
      // A sampler must be bound even when the shader never reads it; the
      // positions texture stands in while collision is off.
      sizeTexture: o ? e : n.previousPositionTexture
    });
    const r = t.beginRenderPass({
      framebuffer: n.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.runCommand.draw(r), r.end();
  }
  /**
   * Destruction order matters
   * Models -> Framebuffers -> Textures -> UniformStores -> Buffers
   */
  destroy() {
    var e, t;
    (e = this.runCommand) == null || e.destroy(), this.runCommand = void 0, this.linkFirstIndicesAndAmountTexture && !this.linkFirstIndicesAndAmountTexture.destroyed && this.linkFirstIndicesAndAmountTexture.destroy(), this.linkFirstIndicesAndAmountTexture = void 0, this.neighborAndSpringTexture && !this.neighborAndSpringTexture.destroyed && this.neighborAndSpringTexture.destroy(), this.neighborAndSpringTexture = void 0, this.randomDistanceTexture && !this.randomDistanceTexture.destroyed && this.randomDistanceTexture.destroy(), this.randomDistanceTexture = void 0, (t = this.uniformStore) == null || t.destroy(), this.uniformStore = void 0, this.vertexCoordBuffer && !this.vertexCoordBuffer.destroyed && this.vertexCoordBuffer.destroy(), this.vertexCoordBuffer = void 0;
  }
}
const ct = `#version 300 es
precision highp float;

in vec4 vColor;
out vec4 fragColor;

void main() {
  fragColor = vColor;
}`, tn = `#version 300 es
precision highp float;

// Aggregates each point into its grid cell. A level is a plain 2D grid of
// \`levelGridSize\` cells per axis rendered one texel per cell; additive blending
// accumulates [sum(x), sum(y), count, 0] per cell via calculate-level.frag.

uniform sampler2D positionsTexture;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform calculateLevelsPreciseUniforms {
  float levelGridSize;
  float cellSize;
} calculateLevelsPrecise;

#define levelGridSize calculateLevelsPrecise.levelGridSize
#define cellSize (texelFetch(dataBoundsTexture, ivec2(0), 0).z / levelGridSize)
#else
uniform float levelGridSize;
uniform float cellSize;
#endif

// @grid-cell

in vec2 pointIndices;

out vec4 vColor;

void main() {
  vColor = vec4(0.0);

  ivec2 pointTexel = ivec2(pointIndices);

  // Absent points must not enter the grid — a NaN position bins to a NaN cell and
  // poisons the centermass that drives repulsion for every point. (exit.G = absent)
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vColor = vec4(pointPosition.rg, 1.0, 0.0);

  // The clamp must match the force shaders exactly, or boundary points fall out
  // of the level decomposition's exactly-once coverage.
  int gridSize = int(levelGridSize);
  ivec2 cell = gridCell(pointPosition.rg, levelGridSize);

  vec2 levelPosition = 2.0 * (vec2(cell) + 0.5) / levelGridSize - 1.0;
  gl_Position = vec4(levelPosition, 0.0, 1.0);
  gl_PointSize = 1.0;
}
`, nn = `#version 300 es
precision highp float;

// 3D analog of calculate-level.vert: aggregates each point into its octree cell.
// A level is a 3D grid of \`levelGridSize\` cells per axis, flattened into a 2D
// texture by tiling the z-slices in a grid of \`tilesPerRow\` tiles per row.
// Additive blending accumulates [sum(x), sum(y), count, sum(z)] per cell —
// the same payload layout as the ForceCenter centermass aggregation.

uniform sampler2D positionsTexture;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform calculateLevels3DUniforms {
  float pointsTextureSize;
  float levelGridSize;
  float cellSize;
  float tilesPerRow;
  float levelTextureWidth;
  float levelTextureHeight;
} calculateLevels3D;

#define pointsTextureSize calculateLevels3D.pointsTextureSize
#define levelGridSize calculateLevels3D.levelGridSize
#define cellSize (texelFetch(dataBoundsTexture, ivec2(0), 0).z / levelGridSize)
#define tilesPerRow calculateLevels3D.tilesPerRow
#define levelTextureWidth calculateLevels3D.levelTextureWidth
#define levelTextureHeight calculateLevels3D.levelTextureHeight
#else
uniform float pointsTextureSize;
uniform float levelGridSize;
uniform float cellSize;
uniform float tilesPerRow;
uniform float levelTextureWidth;
uniform float levelTextureHeight;
#endif

// @grid-cell

in vec2 pointIndices;

out vec4 vColor;

void main() {
  ivec2 pointTexel = ivec2(pointIndices);

  vColor = vec4(0.0);

  // Absent points must not enter the octree — a NaN position bins to a NaN cell and
  // poisons the centermass that drives repulsion for every point. (exit.G = absent)
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  // z lives in the position alpha channel
  vec3 position = vec3(pointPosition.rg, pointPosition.a);
  vColor = vec4(position.xy, 1.0, position.z);

  // The clamp must match the force shaders exactly, or edge points fall out of
  // the level decomposition's exactly-once coverage.
  int gridSize = int(levelGridSize);
  ivec3 cell = gridCell(position, levelGridSize);

  int rowTiles = int(tilesPerRow);
  ivec2 pixel = ivec2(
    (cell.z % rowTiles) * gridSize + cell.x,
    (cell.z / rowTiles) * gridSize + cell.y
  );

  vec2 levelPosition = 2.0 * (vec2(pixel) + 0.5) / vec2(levelTextureWidth, levelTextureHeight) - 1.0;
  gl_Position = vec4(levelPosition, 0.0, 1.0);
  gl_PointSize = 1.0;
}
`, sn = `#version 300 es
precision highp float;

// One grid level of precise many-body repulsion (Barnes-Hut-style approximation).

uniform sampler2D positionsTexture;
uniform sampler2D levelTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceLevelPreciseUniforms {
  float levelGridSize;
  float cellSize;
  float isFirstLevel;
  float alpha;
  float repulsion;
  float shellRadius;
  float parentShellRadius;
} forceLevelPrecise;

#define levelGridSize forceLevelPrecise.levelGridSize
#define cellSize (texelFetch(dataBoundsTexture, ivec2(0), 0).z / levelGridSize)
#define isFirstLevel forceLevelPrecise.isFirstLevel
#define alpha forceLevelPrecise.alpha
#define repulsion forceLevelPrecise.repulsion
#define shellRadius forceLevelPrecise.shellRadius
#define parentShellRadius forceLevelPrecise.parentShellRadius
#else
uniform float levelGridSize;
uniform float cellSize;
uniform float isFirstLevel;
uniform float alpha;
uniform float repulsion;
uniform float shellRadius;
uniform float parentShellRadius;
#endif

// @grid-cell

out vec4 fragColor;

// Repulsion from one cell's center of mass — a d3-style clamped
// inverse-distance falloff.
vec2 cellVelocity(ivec2 cell, vec2 position) {
  vec4 centermass = texelFetch(levelTexture, cell, 0);
  // Count-only guard: zero coordinate sums are legitimate, but dividing by a zero
  // count would produce NaN that additive blending propagates into the velocity FBO.
  if (centermass.b <= 0.0) return vec2(0.0);
  vec2 centermassPosition = centermass.rg / centermass.b;
  vec2 distVector = position - centermassPosition;
  float l = dot(distVector, distVector);
  if (l <= 0.0) return vec2(0.0);
  float distanceMin2 = 1.0;
  if (l < distanceMin2) l = sqrt(distanceMin2 * l);
  float addV = alpha * repulsion * centermass.b / sqrt(l);
  return addV * normalize(distVector);
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec2 position = pointPosition.rg;

  int gridSize = int(levelGridSize);
  // Must match the aggregation shader's cell formula exactly.
  ivec2 pointCell = gridCell(position, levelGridSize);

  vec2 velocity = vec2(0.0);

  if (isFirstLevel > 0.5) {
    for (int j = 0; j < gridSize; j += 1) {
      for (int i = 0; i < gridSize; i += 1) {
        ivec2 cell = ivec2(i, j);
        ivec2 cellDist = abs(cell - pointCell);
        if (max(cellDist.x, cellDist.y) <= int(shellRadius)) continue;
        velocity += cellVelocity(cell, position);
      }
    }
  } else {
    int parentShell = int(parentShellRadius);
    int blockSize = 2 * (2 * parentShell + 1);
    ivec2 base = (pointCell / 2) * 2 - 2 * parentShell;
    for (int j = 0; j < blockSize; j += 1) {
      for (int i = 0; i < blockSize; i += 1) {
        ivec2 cell = base + ivec2(i, j);
        // Bounds check must precede texelFetch (out-of-range fetches are undefined).
        if (any(lessThan(cell, ivec2(0))) || any(greaterThanEqual(cell, ivec2(gridSize)))) continue;
        ivec2 cellDist = abs(cell - pointCell);
        if (max(cellDist.x, cellDist.y) <= int(shellRadius)) continue;
        velocity += cellVelocity(cell, position);
      }
    }
  }

  fragColor = vec4(velocity, 0.0, 0.0);
}
`, on = `#version 300 es
precision highp float;

// One octree level of 3D many-body repulsion (Barnes-Hut-style approximation).

uniform sampler2D positionsTexture;
uniform sampler2D levelTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceLevel3DUniforms {
  float levelGridSize;
  float cellSize;
  float tilesPerRow;
  float isFirstLevel;
  float alpha;
  float repulsion;
  float shellRadius;
  float parentShellRadius;
} forceLevel3D;

#define levelGridSize forceLevel3D.levelGridSize
#define cellSize (texelFetch(dataBoundsTexture, ivec2(0), 0).z / levelGridSize)
#define tilesPerRow forceLevel3D.tilesPerRow
#define isFirstLevel forceLevel3D.isFirstLevel
#define alpha forceLevel3D.alpha
#define repulsion forceLevel3D.repulsion
#define shellRadius forceLevel3D.shellRadius
#define parentShellRadius forceLevel3D.parentShellRadius
#else
uniform float levelGridSize;
uniform float cellSize;
uniform float tilesPerRow;
uniform float isFirstLevel;
uniform float alpha;
uniform float repulsion;
uniform float shellRadius;
uniform float parentShellRadius;
#endif

// @grid-cell

in vec2 textureCoords;
out vec4 fragColor;

// Repulsion from one cell's center of mass — the 3D transcription of the 2D
// calculateAdditionalVelocity (same d3-style clamped inverse-distance falloff).
vec3 cellVelocity(ivec3 cell, int gridSize, int rowTiles, vec3 position) {
  ivec2 pixel = ivec2(
    (cell.z % rowTiles) * gridSize + cell.x,
    (cell.z / rowTiles) * gridSize + cell.y
  );
  vec4 centermass = texelFetch(levelTexture, pixel, 0);
  // Count-only guard: zero coordinate sums are legitimate, but dividing by a zero
  // count would produce NaN that additive blending propagates into the velocity FBO.
  if (centermass.b <= 0.0) return vec3(0.0);
  vec3 centermassPosition = vec3(centermass.r, centermass.g, centermass.a) / centermass.b;
  vec3 distVector = position - centermassPosition;
  float l = dot(distVector, distVector);
  if (l <= 0.0) return vec3(0.0);
  float distanceMin2 = 1.0;
  if (l < distanceMin2) l = sqrt(distanceMin2 * l);
  float addV = alpha * repulsion * centermass.b / sqrt(l);
  return addV * normalize(distVector);
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec3 position = vec3(pointPosition.rg, pointPosition.a);

  int gridSize = int(levelGridSize);
  int rowTiles = int(tilesPerRow);
  // Must match the aggregation shader's cell formula exactly.
  ivec3 pointCell = gridCell(position, levelGridSize);

  vec3 velocity = vec3(0.0);

  if (isFirstLevel > 0.5) {
    for (int k = 0; k < gridSize; k += 1) {
      for (int j = 0; j < gridSize; j += 1) {
        for (int i = 0; i < gridSize; i += 1) {
          ivec3 cell = ivec3(i, j, k);
          ivec3 cellDist = abs(cell - pointCell);
          if (max(max(cellDist.x, cellDist.y), cellDist.z) <= int(shellRadius)) continue;
          velocity += cellVelocity(cell, gridSize, rowTiles, position);
        }
      }
    }
  } else {
    int parentShell = int(parentShellRadius);
    int blockSize = 2 * (2 * parentShell + 1);
    ivec3 base = (pointCell / 2) * 2 - 2 * parentShell;
    for (int k = 0; k < blockSize; k += 1) {
      for (int j = 0; j < blockSize; j += 1) {
        for (int i = 0; i < blockSize; i += 1) {
          ivec3 cell = base + ivec3(i, j, k);
          // Bounds check must precede texelFetch (out-of-range fetches are undefined).
          if (any(lessThan(cell, ivec3(0))) || any(greaterThanEqual(cell, ivec3(gridSize)))) continue;
          ivec3 cellDist = abs(cell - pointCell);
          if (max(max(cellDist.x, cellDist.y), cellDist.z) <= int(shellRadius)) continue;
          velocity += cellVelocity(cell, gridSize, rowTiles, position);
        }
      }
    }
  }

  // z velocity lives in the blue channel (update-position.frag SPACE_3D contract) —
  // unlike the 2D force shaders, which write a constant 1.0 there.
  fragColor = vec4(velocity, 0.0);
}
`, rn = `#version 300 es
precision highp float;
// Fragment shaders default int to mediump, guaranteed only to 32767 —
// point indices go far higher.
precision highp int;

// Near-field pass of the precise grid repulsion (P3M-style). After the finest
// level pass, the only un-accumulated region is the 3×3 neighborhood of the
// point's cell.
//
// Cell centroids exert a purely radial force there, which flattens dense hubs
// into disks and petals — even as a residual for unsampled mass, the centroid
// bias dominates (tangential repulsion scaled by ~K/n never spreads a dense
// clump before alpha decays). So the near field is a pure Monte-Carlo estimator
// instead: the K depth-peeled points of a cell are a uniform random subset
// (re-drawn every tick by build-nearfield-slots.vert), and weighting each
// sampled pairwise force by count/sampled makes the expected force equal the
// exact all-pairs sum — unbiased, no centroid term. Cells holding ≤ K points
// are sampled exhaustively, so their forces are exact. The per-tick sampling
// noise acts as annealed jitter: it shrinks with alpha and is precisely what
// breaks clumps apart. The point itself is excluded from both the sample and
// the count.

uniform sampler2D positionsTexture;
uniform sampler2D levelTexture;
uniform sampler2D randomValues;
// All near-field slots live in one array texture (one layer per depth-peeling
// pass), so the slot count is a runtime uniform instead of a hard-wired list
// of sampler2Ds. Float data — highp, the default sampler precision is lowp.
// Even slots in one array, odd slots in the other, slot s at layer s / 2 (see
// NearFieldSlots in index.ts). Float data — highp.
uniform highp sampler2DArray slotsEven;
uniform highp sampler2DArray slotsOdd;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceNearFieldUniforms {
  float pointsTextureSize;
  float levelGridSize;
  float maxStep;
  float alpha;
  float repulsion;
  float slotCount;
} forceNearField;

#define pointsTextureSize forceNearField.pointsTextureSize
#define levelGridSize forceNearField.levelGridSize
#define maxStep forceNearField.maxStep
#define alpha forceNearField.alpha
#define repulsion forceNearField.repulsion
#define slotCount forceNearField.slotCount
#else
uniform float pointsTextureSize;
uniform float levelGridSize;
uniform float maxStep;
uniform float alpha;
uniform float repulsion;
uniform float slotCount;
#endif

// @grid-cell

out vec4 fragColor;

// Same clamped inverse-distance falloff as the level passes (must stay identical).
vec2 pairwiseVelocity(vec2 position, vec2 otherPosition, vec2 randomDir) {
  vec2 distVector = position - otherPosition;
  float l = dot(distVector, distVector);
  if (l <= 0.0) {
    // Exactly coincident points have no separation direction, so an inverse-distance
    // force is undefined and they would stay stacked forever — a stack's cell count
    // then repels everything around it, carving a void ring. Kick along this point's
    // random vector instead (each point has a different one, so a pile disperses).
    distVector = randomDir;
    l = dot(distVector, distVector);
    if (l <= 0.0) return vec2(0.0);
  }
  float distanceMin2 = 1.0;
  if (l < distanceMin2) l = sqrt(distanceMin2 * l);
  float addV = alpha * repulsion / sqrt(l);
  return addV * normalize(distVector);
}

// One peeled slot of a cell: the unweighted pairwise force from the sampled
// point, counting it toward the sample size. Empty slots and the point itself
// contribute nothing.
vec2 slotVelocity(vec2 slot, vec2 position, float selfIndex, vec2 randomDir, inout float sampled) {
  float index = slot.x;
  // Skip empty slots (index -1) and the point itself. This exact \`==\` — and the
  // texel math just below — count on a point index fitting exactly in a float,
  // which only holds for whole numbers up to ~16.7M (2^24). That's every
  // realistic graph; you'd need a points texture bigger than 4096² to get there.
  // Past that, indices start rounding, so a point could sample the wrong texel or
  // fail to skip itself — but you'd hit memory limits long before it matters.
  if (index < 0.0 || index == selfIndex) return vec2(0.0);
  int size = int(pointsTextureSize);
  int i = int(index);
  vec4 other = texelFetch(positionsTexture, ivec2(i % size, i / size), 0);
  sampled += 1.0;
  return pairwiseVelocity(position, other.rg, randomDir);
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec2 position = pointPosition.rg;
  // One fragment per point: the fragment's pixel is the point's texel.
  float selfIndex = floor(gl_FragCoord.y) * pointsTextureSize + floor(gl_FragCoord.x);
  vec4 random = texelFetch(randomValues, pointTexel, 0);

  int gridSize = int(levelGridSize);
  ivec2 pointCell = gridCell(position, levelGridSize);

  vec2 velocity = vec2(0.0);

  for (int j = -1; j <= 1; j += 1) {
    for (int i = -1; i <= 1; i += 1) {
      ivec2 cell = pointCell + ivec2(i, j);
      if (any(lessThan(cell, ivec2(0))) || any(greaterThanEqual(cell, ivec2(gridSize)))) continue;

      // [sum(x), sum(y), count, 0] — only the count is used here.
      vec4 aggregate = texelFetch(levelTexture, cell, 0);
      // The count never includes the point itself in the estimate.
      bool ownCell = (i == 0 && j == 0);
      float others = aggregate.b - (ownCell ? 1.0 : 0.0);
      if (others <= 0.0) continue;

      vec2 pairSum = vec2(0.0);
      float sampled = 0.0;
      // One layer per depth-peeling pass. An exhausted cell peels empty slots
      // (index -1) for the remaining layers; the early break skips them —
      // empty layers can't be followed by occupied ones within a cell.
      int slots = int(slotCount);
      for (int s = 0; s < slots; s += 1) {
        ivec3 layer = ivec3(cell, s >> 1);
        vec2 slot = (s & 1) == 0 ? texelFetch(slotsEven, layer, 0).rg : texelFetch(slotsOdd, layer, 0).rg;
        if (slot.x < 0.0) break;
        pairSum += slotVelocity(slot, position, selfIndex, random.rg, sampled);
      }

      // Horvitz–Thompson weighting: the sample is uniform among the cell's
      // other points (conditioned on whether the point itself was peeled),
      // so scaling by others/sampled gives E[force] = exact all-pairs sum.
      // Exhaustively peeled cells (others == sampled) are exact.
      if (sampled > 0.0) velocity += (others / sampled) * pairSum;
    }
  }

  // Random jitter proportional to the velocity, to keep points from sticking.
  velocity += velocity * random.rg;

  // Bound the per-tick kick to a fixed length. The estimator is unbiased
  // but high-variance: in a cell holding far more points than sampled slots, the
  // count/sampled weight can turn a few close samples into a huge one-tick kick.
  // Unbounded, that flings points across the screen at startup and — because the
  // weight is largest where density is highest — ejects points from dense cluster
  // centers, leaving voids. Clamping the magnitude keeps the spreading direction
  // while capping the fling; genuine spreading kicks are far below this bound and
  // pass through untouched. The far-field grid levels still drive bulk expansion.
  float speed = length(velocity);
  if (speed > maxStep) velocity *= maxStep / speed;

  fragColor = vec4(velocity, 0.0, 0.0);
}
`, an = `#version 300 es
precision highp float;
// Fragment shaders default int to mediump, guaranteed only to 32767 —
// point indices go far higher.
precision highp int;

// Near-field pass of the 3D octree repulsion (P3M-style). After the finest level
// pass, the only un-accumulated region is the 3³ neighborhood of the point's cell.
//
// Cell centroids exert a purely radial force there, which flattens dense hubs
// into disks and petals — even as a residual for unsampled mass, the centroid
// bias dominates (tangential repulsion scaled by ~K/n never spreads a dense
// clump before alpha decays). So the near field is a pure Monte-Carlo estimator
// instead: the K depth-peeled points of a cell are a uniform random subset
// (re-drawn every tick by build-nearfield-slots-3d.vert), and weighting each
// sampled pairwise force by count/sampled makes the expected force equal the
// exact all-pairs sum — unbiased, no centroid term. Cells holding ≤ K points
// are sampled exhaustively, so their forces are exact. The per-tick sampling
// noise acts as annealed jitter: it shrinks with alpha and is precisely what
// breaks clumps apart. The point itself is excluded from both the sample and
// the count.

uniform sampler2D positionsTexture;
uniform sampler2D levelTexture;
uniform sampler2D randomValues;
// All near-field slots live in one array texture (one layer per depth-peeling
// pass), so the slot count is a runtime uniform instead of a hard-wired list
// of sampler2Ds. Each layer is the finest level's tiled z-slice image. Float
// data — highp, the default sampler precision is lowp.
// Even slots in one array, odd slots in the other, slot s at layer s / 2 (see
// NearFieldSlots in index.ts). Float data — highp.
uniform highp sampler2DArray slotsEven;
uniform highp sampler2DArray slotsOdd;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceNearField3DUniforms {
  float pointsTextureSize;
  float levelGridSize;
  float cellSize;
  float tilesPerRow;
  float alpha;
  float repulsion;
  float slotCount;
} forceNearField3D;

#define pointsTextureSize forceNearField3D.pointsTextureSize
#define levelGridSize forceNearField3D.levelGridSize
#define cellSize (texelFetch(dataBoundsTexture, ivec2(0), 0).z / levelGridSize)
#define tilesPerRow forceNearField3D.tilesPerRow
#define alpha forceNearField3D.alpha
#define repulsion forceNearField3D.repulsion
#define slotCount forceNearField3D.slotCount
#else
uniform float pointsTextureSize;
uniform float levelGridSize;
uniform float cellSize;
uniform float tilesPerRow;
uniform float alpha;
uniform float repulsion;
uniform float slotCount;
#endif

// @grid-cell

in vec2 textureCoords;
out vec4 fragColor;

// Same clamped inverse-distance falloff as the level passes (must stay identical).
vec3 pairwiseVelocity(vec3 position, vec3 otherPosition, float mass) {
  vec3 distVector = position - otherPosition;
  float l = dot(distVector, distVector);
  if (l <= 0.0) return vec3(0.0);
  float distanceMin2 = 1.0;
  if (l < distanceMin2) l = sqrt(distanceMin2 * l);
  float addV = alpha * repulsion * mass / sqrt(l);
  return addV * normalize(distVector);
}

// One peeled slot of a cell: the unweighted pairwise force from the sampled
// point, counting it toward the sample size. Empty slots and the point itself
// contribute nothing.
vec3 slotVelocity(vec2 slot, vec3 position, float selfIndex, inout float sampled) {
  float index = slot.x;
  if (index < 0.0 || index == selfIndex) return vec3(0.0);
  int size = int(pointsTextureSize);
  int i = int(index);
  vec4 other = texelFetch(positionsTexture, ivec2(i % size, i / size), 0);
  sampled += 1.0;
  return pairwiseVelocity(position, vec3(other.rg, other.a), 1.0);
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec3 position = vec3(pointPosition.rg, pointPosition.a);
  float selfIndex = pointPosition.b;
  vec4 random = texelFetch(randomValues, pointTexel, 0);

  int gridSize = int(levelGridSize);
  int rowTiles = int(tilesPerRow);
  ivec3 pointCell = gridCell(position, levelGridSize);

  vec3 velocity = vec3(0.0);

  for (int k = -1; k <= 1; k += 1) {
    for (int j = -1; j <= 1; j += 1) {
      for (int i = -1; i <= 1; i += 1) {
        ivec3 cell = pointCell + ivec3(i, j, k);
        if (any(lessThan(cell, ivec3(0))) || any(greaterThanEqual(cell, ivec3(gridSize)))) continue;
        ivec2 pixel = ivec2(
          (cell.z % rowTiles) * gridSize + cell.x,
          (cell.z / rowTiles) * gridSize + cell.y
        );

        // [sum(x), sum(y), count, sum(z)] — only the count is used here.
        vec4 aggregate = texelFetch(levelTexture, pixel, 0);
        // The count never includes the point itself in the estimate.
        bool ownCell = (i == 0 && j == 0 && k == 0);
        float others = aggregate.b - (ownCell ? 1.0 : 0.0);
        if (others <= 0.0) continue;

        vec3 pairSum = vec3(0.0);
        float sampled = 0.0;
        // One layer per depth-peeling pass. An exhausted cell peels empty slots
        // (index -1) for the remaining layers; the early break skips them —
        // empty layers can't be followed by occupied ones within a cell.
        int slots = int(slotCount);
        for (int s = 0; s < slots; s += 1) {
          ivec3 layer = ivec3(pixel, s >> 1);
          vec2 slot = (s & 1) == 0 ? texelFetch(slotsEven, layer, 0).rg : texelFetch(slotsOdd, layer, 0).rg;
          if (slot.x < 0.0) break;
          pairSum += slotVelocity(slot, position, selfIndex, sampled);
        }

        // Horvitz–Thompson weighting: the sample is uniform among the cell's
        // other points (conditioned on whether the point itself was peeled),
        // so scaling by others/sampled gives E[force] = exact all-pairs sum.
        // Exhaustively peeled cells (others == sampled) are exact.
        if (sampled > 0.0) velocity += (others / sampled) * pairSum;
      }
    }
  }

  // Random jitter proportional to the velocity, like the 2D centermass fallback.
  velocity += velocity * random.rgb;

  // z velocity lives in the blue channel (update-position.frag SPACE_3D contract).
  fragColor = vec4(velocity, 0.0);
}
`, ln = `#version 300 es
precision highp float;

// One depth-peeling pass of the near-field point-slot build (2D).
//
// The precise grid's near field needs actual point-to-point forces (cell
// centroids alone exert a purely radial force that flattens dense hubs into
// disks and spikes). Each peeling pass selects, per finest-level cell, the
// not-yet-peeled point with the smallest per-tick random hash: the depth test
// keeps the smallest \`hashValue\` among eligible points, and eligibility excludes
// points already captured by the previous slot (hash <= previous slot's hash).
// Running K passes yields a uniform random K-subset per cell, re-randomized
// every tick via \`randomSeed\`; force-nearfield.frag turns it into an unbiased
// estimate of the cell's exact all-pairs repulsion (Monte-Carlo P3M).
//
// The 3D counterpart is build-nearfield-slots-3d.vert, which bins into a tiled
// octree layout instead of this flat grid.

uniform sampler2D positionsTexture;
// The slot array holding pass k−1 (the other one of the two, see NearFieldSlots
// in index.ts); previousLayer is its layer. Float data — highp.
uniform highp sampler2DArray previousSlot;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform buildNearFieldSlotsUniforms {
  float pointsTextureSize;
  float levelGridSize;
  float cellSize;
  float hasPreviousSlot;
  float randomSeed;
  float previousLayer;
} buildNearFieldSlots;

#define pointsTextureSize buildNearFieldSlots.pointsTextureSize
#define levelGridSize buildNearFieldSlots.levelGridSize
#define cellSize (texelFetch(dataBoundsTexture, ivec2(0), 0).z / levelGridSize)
#define hasPreviousSlot buildNearFieldSlots.hasPreviousSlot
#define randomSeed buildNearFieldSlots.randomSeed
#define previousLayer buildNearFieldSlots.previousLayer
#else
uniform float pointsTextureSize;
uniform float levelGridSize;
uniform float cellSize;
uniform float hasPreviousSlot;
uniform float randomSeed;
uniform float previousLayer;
#endif

// @grid-cell

in vec2 pointIndices;

out vec2 slotData; // [point index, hash]

void main() {
  ivec2 pointTexel = ivec2(pointIndices);

  // Absent points must not be captured as neighbors — a NaN position bins to an
  // undefined cell and its distance poisons the force of every point sampling
  // that slot. Same guard as calculate-level.vert. (exit.G = absent)
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) {
    slotData = vec2(-1.0, 1.0);
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 1.0;
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  float index = pointIndices.y * pointsTextureSize + pointIndices.x;

  // Per-tick random ordering via an integer hash (lowbias32). A fract(sin(...))
  // hash breaks down here: at large point indices GPU sin() loses precision
  // (differently per vendor), producing correlated or colliding hashes — and a
  // hash collision makes the peeling test below silently drop a point from the
  // sample. Integer ops are exact everywhere, and both inputs are exact (the
  // index is an integer-valued float; floatBitsToUint reinterprets seed bits).
  uint h = uint(index) ^ floatBitsToUint(randomSeed);
  h ^= h >> 16u;
  h *= 0x7feb352du;
  h ^= h >> 15u;
  h *= 0x846ca68bu;
  h ^= h >> 16u;
  // Top 24 bits only, so the value is exactly representable in a float32 and
  // round-trips bit-exactly through the slot texture into the next pass's
  // comparison. Kept strictly inside (0, 1) so the depth range is safe.
  float hashValue = (float(h >> 8u) + 0.5) / 16777216.0;
  hashValue = 0.001 + hashValue * 0.998;

  // Must match the cell formula of the aggregation and force shaders exactly.
  int gridSize = int(levelGridSize);
  ivec2 cell = gridCell(pointPosition.rg, levelGridSize);

  if (hasPreviousSlot > 0.5) {
    vec2 previous = texelFetch(previousSlot, ivec3(cell, int(previousLayer)), 0).rg;
    // Eligible only if the previous slot captured a point with a smaller hash.
    // An empty previous slot (index -1) means the cell is exhausted — otherwise
    // this pass would re-capture already-peeled points and double-count them.
    if (previous.x < 0.0 || hashValue <= previous.y) {
      slotData = vec2(-1.0, 1.0);
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      gl_PointSize = 1.0;
      return;
    }
  }

  slotData = vec2(index, hashValue);
  vec2 ndc = 2.0 * (vec2(cell) + 0.5) / levelGridSize - 1.0;
  // The depth test (less) keeps the eligible point with the smallest hash.
  gl_Position = vec4(ndc, hashValue * 2.0 - 1.0, 1.0);
  gl_PointSize = 1.0;
}
`, dn = `#version 300 es
precision highp float;

// One depth-peeling pass of the near-field point-slot build.
//
// The octree's near field needs actual point-to-point forces (cell centroids
// alone exert a purely radial force that flattens dense hubs into disks and
// spikes). Each peeling pass selects, per finest-level cell, the not-yet-peeled
// point with the smallest per-tick random hash: the depth test keeps the
// smallest \`hashValue\` among eligible points, and eligibility excludes points
// already captured by the previous slot (hash <= previous slot's hash). Running
// K passes yields a uniform random K-subset per cell, re-randomized every tick
// via \`randomSeed\`; force-nearfield-3d.frag turns it into an unbiased estimate
// of the cell's exact all-pairs repulsion (Monte-Carlo P3M).

uniform sampler2D positionsTexture;
// The slot array holding pass k−1 (the other one of the two, see NearFieldSlots
// in index.ts); previousLayer is its layer. Float data — highp.
uniform highp sampler2DArray previousSlot;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform buildNearFieldSlots3DUniforms {
  float pointsTextureSize;
  float levelGridSize;
  float cellSize;
  float tilesPerRow;
  float levelTextureWidth;
  float levelTextureHeight;
  float hasPreviousSlot;
  float randomSeed;
  float previousLayer;
} buildNearFieldSlots3D;

#define pointsTextureSize buildNearFieldSlots3D.pointsTextureSize
#define levelGridSize buildNearFieldSlots3D.levelGridSize
#define cellSize (texelFetch(dataBoundsTexture, ivec2(0), 0).z / levelGridSize)
#define tilesPerRow buildNearFieldSlots3D.tilesPerRow
#define levelTextureWidth buildNearFieldSlots3D.levelTextureWidth
#define levelTextureHeight buildNearFieldSlots3D.levelTextureHeight
#define hasPreviousSlot buildNearFieldSlots3D.hasPreviousSlot
#define randomSeed buildNearFieldSlots3D.randomSeed
#define previousLayer buildNearFieldSlots3D.previousLayer
#else
uniform float pointsTextureSize;
uniform float levelGridSize;
uniform float cellSize;
uniform float tilesPerRow;
uniform float levelTextureWidth;
uniform float levelTextureHeight;
uniform float hasPreviousSlot;
uniform float randomSeed;
uniform float previousLayer;
#endif

// @grid-cell

in vec2 pointIndices;

out vec2 slotData; // [point index, hash]

void main() {
  ivec2 pointTexel = ivec2(pointIndices);

  // Absent points must not be captured as neighbors — a NaN position bins to an
  // undefined cell and its distance poisons the force of every point sampling
  // that slot. Same guard as calculate-level-3d.vert. (exit.G = absent)
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) {
    slotData = vec2(-1.0, 1.0);
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 1.0;
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec3 position = vec3(pointPosition.rg, pointPosition.a);
  float index = pointIndices.y * pointsTextureSize + pointIndices.x;

  // Per-tick random ordering via an integer hash (lowbias32). A fract(sin(...))
  // hash breaks down here: at large point indices GPU sin() loses precision
  // (differently per vendor), producing correlated or colliding hashes — and a
  // hash collision makes the peeling test below silently drop a point from the
  // sample. Integer ops are exact everywhere, and both inputs are exact (the
  // index is an integer-valued float; floatBitsToUint reinterprets seed bits).
  uint h = uint(index) ^ floatBitsToUint(randomSeed);
  h ^= h >> 16u;
  h *= 0x7feb352du;
  h ^= h >> 15u;
  h *= 0x846ca68bu;
  h ^= h >> 16u;
  // Top 24 bits only, so the value is exactly representable in a float32 and
  // round-trips bit-exactly through the slot texture into the next pass's
  // comparison. Kept strictly inside (0, 1) so the depth range is safe.
  float hashValue = (float(h >> 8u) + 0.5) / 16777216.0;
  hashValue = 0.001 + hashValue * 0.998;

  // Must match the cell formula of the aggregation and force shaders exactly.
  int gridSize = int(levelGridSize);
  ivec3 cell = gridCell(position, levelGridSize);
  int rowTiles = int(tilesPerRow);
  ivec2 pixel = ivec2(
    (cell.z % rowTiles) * gridSize + cell.x,
    (cell.z / rowTiles) * gridSize + cell.y
  );

  if (hasPreviousSlot > 0.5) {
    vec2 previous = texelFetch(previousSlot, ivec3(pixel, int(previousLayer)), 0).rg;
    // Eligible only if the previous slot captured a point with a smaller hash.
    // An empty previous slot (index -1) means the cell is exhausted — otherwise
    // this pass would re-capture already-peeled points and double-count them.
    if (previous.x < 0.0 || hashValue <= previous.y) {
      slotData = vec2(-1.0, 1.0);
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      gl_PointSize = 1.0;
      return;
    }
  }

  slotData = vec2(index, hashValue);
  vec2 ndc = 2.0 * (vec2(pixel) + 0.5) / vec2(levelTextureWidth, levelTextureHeight) - 1.0;
  // The depth test (less) keeps the eligible point with the smallest hash.
  gl_Position = vec4(ndc, hashValue * 2.0 - 1.0, 1.0);
  gl_PointSize = 1.0;
}
`, hn = `#version 300 es
precision highp float;
// Fragment shaders default int to mediump, guaranteed only to 32767 —
// point indices go far higher.
precision highp int;

// Exact all-pairs repulsion for small 2D graphs. One fragment per point, looping
// over every other point — O(n²) total, but below the brute-force threshold a
// single pass is both cheaper than the grid pyramid's sequential depth-peeling
// passes and exact at any cell occupancy: no Monte-Carlo sampling, hence none
// of the per-tick re-sampling noise that shows up as shimmer in dense layouts
// (see force-nearfield.frag for the sampled path used above the threshold).

uniform sampler2D positionsTexture;
uniform sampler2D randomValues;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceBruteForceUniforms {
  float pointsTextureSize;
  float pointsNumber;
  float alpha;
  float repulsion;
  float maxStep;
} forceBruteForce;

#define pointsTextureSize forceBruteForce.pointsTextureSize
#define pointsNumber forceBruteForce.pointsNumber
#define alpha forceBruteForce.alpha
#define repulsion forceBruteForce.repulsion
#define maxStep forceBruteForce.maxStep
#else
uniform float pointsTextureSize;
uniform float pointsNumber;
uniform float alpha;
uniform float repulsion;
uniform float maxStep;
#endif

in vec2 textureCoords;
out vec4 fragColor;

// Same clamped inverse-distance falloff as the grid-path shaders (must stay identical).
vec2 pairwiseVelocity(vec2 position, vec2 otherPosition, vec2 randomDir) {
  vec2 distVector = position - otherPosition;
  float l = dot(distVector, distVector);
  if (l <= 0.0) {
    // Exactly coincident points have no separation direction, so an
    // inverse-distance force is undefined and they would stay stacked forever.
    // Kick along this point's random vector instead (each point has a
    // different one, so a pile disperses).
    distVector = randomDir;
    l = dot(distVector, distVector);
    if (l <= 0.0) return vec2(0.0);
  }
  float distanceMin2 = 1.0;
  if (l < distanceMin2) l = sqrt(distanceMin2 * l);
  float addV = alpha * repulsion / sqrt(l);
  return addV * normalize(distVector);
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);
  int size = int(pointsTextureSize);
  int selfIndex = pointTexel.y * size + pointTexel.x;
  int count = int(pointsNumber);

  // Fragments beyond the point count are unused texture pixels.
  if (selfIndex >= count) {
    fragColor = vec4(0.0);
    return;
  }

  // An absent point must neither move nor repel (its position is NaN).
  vec4 selfExit = texelFetch(exitTexture, pointTexel, 0);
  if (selfExit.g > 0.5) {
    fragColor = vec4(0.0);
    return;
  }

  vec2 position = texelFetch(positionsTexture, pointTexel, 0).rg;
  vec4 random = texelFetch(randomValues, pointTexel, 0);

  // Pairs are split at the grid path's near-field scale (maxStep = 2 × the
  // finest cell size it would use at this point count): closer pairs
  // correspond to its 3×3 near-field pass — jittered and bounded below, the
  // way that pass bounds its own sum — farther pairs to its level passes,
  // which it leaves unbounded. The same split keeps the dynamics continuous
  // across the point-count threshold between the two paths.
  vec2 nearVelocity = vec2(0.0);
  vec2 farVelocity = vec2(0.0);
  float nearRadius2 = maxStep * maxStep;
  for (int i = 0; i < count; i += 1) {
    if (i == selfIndex) continue;
    ivec2 texel = ivec2(i % size, i / size);
    if (texelFetch(exitTexture, texel, 0).g > 0.5) continue;
    vec2 otherPosition = texelFetch(positionsTexture, texel, 0).rg;
    vec2 distVector = position - otherPosition;
    vec2 pairVelocity = pairwiseVelocity(position, otherPosition, random.rg);
    if (dot(distVector, distVector) < nearRadius2) nearVelocity += pairVelocity;
    else farVelocity += pairVelocity;
  }

  // Random jitter proportional to the near velocity, to keep points from
  // sticking (same as the near-field pass).
  nearVelocity += nearVelocity * random.rg;

  // Bound the per-tick near kick. Exactness alone does not bound it: the
  // falloff still diverges at near-zero separations, and a coincident stack
  // sums n−1 same-direction random kicks into one fling. The clamp caps the
  // magnitude and keeps the direction.
  float speed = length(nearVelocity);
  if (speed > maxStep) nearVelocity *= maxStep / speed;

  fragColor = vec4(farVelocity + nearVelocity, 0.0, 0.0);
}
`, cn = `#version 300 es
precision highp float;

// Exact O(n²) 3D repulsion, used for graphs up to BRUTE_FORCE_3D_MAX_POINTS points
// (larger 3D graphs use the octree passes in calculate-level-3d / force-level-3d /
// force-centermass-3d). It matches the 2D force semantics (d3-style clamped
// inverse-distance falloff) with per-point mass 1.

uniform sampler2D positionsTexture;
uniform sampler2D randomValues;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform forceBruteForceUniforms {
  float pointsTextureSize;
  float pointsNumber;
  float alpha;
  float repulsion;
} forceBruteForce;

#define pointsTextureSize forceBruteForce.pointsTextureSize
#define pointsNumber forceBruteForce.pointsNumber
#define alpha forceBruteForce.alpha
#define repulsion forceBruteForce.repulsion
#else
uniform float pointsTextureSize;
uniform float pointsNumber;
uniform float alpha;
uniform float repulsion;
#endif

in vec2 textureCoords;
out vec4 fragColor;

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  // z lives in the position alpha channel
  vec3 position = vec3(pointPosition.rg, pointPosition.a);
  vec4 random = texelFetch(randomValues, pointTexel, 0);

  vec3 velocity = vec3(0.0);
  int size = int(pointsTextureSize);
  int count = int(pointsNumber);
  ivec2 selfPixel = ivec2(gl_FragCoord.xy);
  int pointIndex = 0;

  for (int j = 0; j < size; j += 1) {
    if (pointIndex >= count) break;
    for (int i = 0; i < size; i += 1) {
      if (pointIndex >= count) break;
      pointIndex += 1;
      if (i == selfPixel.x && j == selfPixel.y) continue;

      vec4 otherPosition = texelFetch(positionsTexture, ivec2(i, j), 0);
      vec3 distVector = position - vec3(otherPosition.rg, otherPosition.a);
      float l = dot(distVector, distVector);
      if (l == 0.0) {
        // Coincident points: kick in this point's own random direction so pairs
        // can separate (each point has a different random value).
        distVector = random.rgb;
        l = dot(distVector, distVector);
        if (l == 0.0) continue;
      }

      // Mirrors the 2D level force: c / dist with a minimum-distance clamp.
      float distanceMin2 = 1.0;
      if (l < distanceMin2) l = sqrt(distanceMin2 * l);
      float addV = alpha * repulsion / sqrt(l);
      velocity += addV * normalize(distVector);
    }
  }

  // Random jitter proportional to the velocity, like the 2D centermass force.
  velocity += velocity * random.rgb;

  fragColor = vec4(velocity, 0.0);
}
`, un = `#version 300 es
precision highp float;
precision highp int;

// Finest-cell occupancy statistics for the near-field sample count. The
// finest level texture holds [sum(x), sum(y), count, …] per cell; this pass
// reduces its count channel over blocks of cells, one fragment per block, into
// [max count, Σ count, Σ count², occupied cells]. The CPU sums the blocks: the
// occupancy a typical point experiences is Σ count² / Σ count — the mean cell
// count weighted by how many points live in each cell, which is what sets the
// sampling noise the eye sees. One pass over 512² cells into 16² blocks is
// 1024 fetches per fragment, well under a tenth of a millisecond.

uniform sampler2D levelTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform occupancyUniforms {
  float levelTextureWidth;
  float levelTextureHeight;
  float blockWidth;
  float blockHeight;
} occupancy;

#define levelTextureWidth occupancy.levelTextureWidth
#define levelTextureHeight occupancy.levelTextureHeight
#define blockWidth occupancy.blockWidth
#define blockHeight occupancy.blockHeight
#else
uniform float levelTextureWidth;
uniform float levelTextureHeight;
uniform float blockWidth;
uniform float blockHeight;
#endif

out vec4 fragColor;

void main() {
  ivec2 block = ivec2(gl_FragCoord.xy);
  ivec2 size = ivec2(levelTextureWidth, levelTextureHeight);
  ivec2 origin = block * ivec2(blockWidth, blockHeight);
  ivec2 end = min(origin + ivec2(blockWidth, blockHeight), size);

  float maxCount = 0.0;
  float sum = 0.0;
  float sumSquares = 0.0;
  float occupied = 0.0;
  for (int y = origin.y; y < end.y; y += 1) {
    for (int x = origin.x; x < end.x; x += 1) {
      float count = texelFetch(levelTexture, ivec2(x, y), 0).b;
      if (count <= 0.0) continue;
      maxCount = max(maxCount, count);
      sum += count;
      sumSquares += count * count;
      occupied += 1.0;
    }
  }

  fragColor = vec4(maxCount, sum, sumSquares, occupied);
}
`, fn = `#version 300 es
precision highp float;

precision highp int;

uniform sampler2D positionsTexture;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform reduceBoundsBucketsUniforms {
  float pointsTextureSize;
  float pointsNumber;
  float bucketGridSize;
  float dimensions;
} reduceBoundsBuckets;

#define pointsTextureSize reduceBoundsBuckets.pointsTextureSize
#define pointsNumber reduceBoundsBuckets.pointsNumber
#define bucketGridSize reduceBoundsBuckets.bucketGridSize
#define dimensions reduceBoundsBuckets.dimensions
#else
uniform float pointsTextureSize;
uniform float pointsNumber;
uniform float bucketGridSize;
uniform float dimensions;
#endif

const float BOUNDS_LIMIT = 1.0e30;

layout(location = 0) out vec4 bounds;
layout(location = 1) out vec4 zBounds;

bool isUsable(vec3 position) {
  uvec3 exponent = floatBitsToUint(position) & 0x7f800000u;
  if (any(equal(exponent, uvec3(0x7f800000u)))) return false;
  return all(lessThanEqual(abs(position), vec3(BOUNDS_LIMIT)));
}

void main() {
  int size = int(pointsTextureSize);
  int buckets = int(bucketGridSize);
  int count = int(pointsNumber);

  ivec2 bucket = ivec2(gl_FragCoord.xy);
  int stride = buckets * buckets;

  vec3 lo = vec3(BOUNDS_LIMIT);
  vec3 hi = vec3(-BOUNDS_LIMIT);

  for (int i = bucket.y * buckets + bucket.x; i < count; i += stride) {
    ivec2 texel = ivec2(i % size, i / size);

    if (texelFetch(exitTexture, texel, 0).g > 0.5) continue;

    vec4 source = texelFetch(positionsTexture, texel, 0);
    vec3 position = vec3(source.rg, dimensions > 2.0 ? source.a : 0.0);
    if (!isUsable(position)) continue;

    lo = min(lo, position);
    hi = max(hi, position);
  }

  bounds = vec4(lo.xy, hi.xy);
  zBounds = vec4(lo.z, hi.z, 0.0, 0.0);
}
`, pn = `#version 300 es
precision highp float;

precision highp int;

uniform sampler2D partialsTexture;
uniform sampler2D partialZTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform reduceBoundsBlocksUniforms {
  float blockSize;
} reduceBoundsBlocks;

#define blockSize reduceBoundsBlocks.blockSize
#else
uniform float blockSize;
#endif

const float BOUNDS_LIMIT = 1.0e30;

layout(location = 0) out vec4 bounds;
layout(location = 1) out vec4 zBounds;

void main() {
  int size = int(blockSize);
  ivec2 first = ivec2(gl_FragCoord.xy) * size;

  vec3 lo = vec3(BOUNDS_LIMIT);
  vec3 hi = vec3(-BOUNDS_LIMIT);
  for (int y = 0; y < size; y += 1) {
    for (int x = 0; x < size; x += 1) {
      vec4 partial = texelFetch(partialsTexture, first + ivec2(x, y), 0);
      vec2 zPartial = texelFetch(partialZTexture, first + ivec2(x, y), 0).xy;
      lo = min(lo, vec3(partial.xy, zPartial.x));
      hi = max(hi, vec3(partial.zw, zPartial.y));
    }
  }

  bounds = vec4(lo.xy, hi.xy);
  zBounds = vec4(lo.z, hi.z, 0.0, 0.0);
}
`, mn = `#version 300 es
precision highp float;

precision highp int;

uniform sampler2D partialsTexture;
uniform sampler2D partialZTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform reduceBoundsFinalUniforms {
  float partialGridSize;
  float minExtent;
  float shiftCellsPerAxis;
  float shiftOffsetX;
  float shiftOffsetY;
  float shiftOffsetZ;
} reduceBoundsFinal;

#define partialGridSize reduceBoundsFinal.partialGridSize
#define minExtent reduceBoundsFinal.minExtent
#define shiftCellsPerAxis reduceBoundsFinal.shiftCellsPerAxis
#define shiftOffsetX reduceBoundsFinal.shiftOffsetX
#define shiftOffsetY reduceBoundsFinal.shiftOffsetY
#define shiftOffsetZ reduceBoundsFinal.shiftOffsetZ
#else
uniform float partialGridSize;
uniform float minExtent;

uniform float shiftCellsPerAxis;

uniform float shiftOffsetX;
uniform float shiftOffsetY;
uniform float shiftOffsetZ;
#endif

const float BOUNDS_LIMIT = 1.0e30;

out vec4 bounds; // [originX, originY, extent, 1 / extent]

void main() {
  int size = int(partialGridSize);

  vec3 lo = vec3(BOUNDS_LIMIT);
  vec3 hi = vec3(-BOUNDS_LIMIT);
  for (int y = 0; y < size; y += 1) {
    for (int x = 0; x < size; x += 1) {
      vec4 partial = texelFetch(partialsTexture, ivec2(x, y), 0);
      vec2 zPartial = texelFetch(partialZTexture, ivec2(x, y), 0).xy;
      lo = min(lo, vec3(partial.xy, zPartial.x));
      hi = max(hi, vec3(partial.zw, zPartial.y));
    }
  }

  if (hi.x < lo.x) {
    lo = vec3(0.0);
    hi = vec3(0.0);
  }

  vec3 centre = 0.5 * (lo + hi);
  float span = max(max(hi.x - lo.x, hi.y - lo.y), hi.z - lo.z);

  float extent = max(span, minExtent);
  vec3 origin = centre - 0.5 * extent;

  if (shiftCellsPerAxis > 1.0) {
    float cell = extent / (shiftCellsPerAxis - 1.0);
    origin -= vec3(shiftOffsetX, shiftOffsetY, shiftOffsetZ) * cell;
    extent += cell;
  }

  bounds = gl_FragCoord.x < 1.0
    ? vec4(origin.xy, extent, 1.0 / extent)
    : vec4(origin.z, 0.0, 0.0, 0.0);
}
`, De = 8, gn = 64, vn = 128, xn = 64;
class Sn {
  constructor(e) {
    this.device = e;
  }
  get texture() {
    var t;
    const e = (t = this.boundsTarget) == null ? void 0 : t.texture;
    return e && !e.destroyed ? e : void 0;
  }
  run(e) {
    const { device: t } = this, { positionsTexture: i, exitTexture: n, pointsTextureSize: s, pointsNumber: o, minExtent: r, originShift: a } = e;
    if (!o || !s || i.destroyed || n.destroyed) return;
    const l = Math.max(gn, Math.min(
      vn,
      2 ** Math.ceil(Math.log2(Math.sqrt(o / xn)))
    )), c = l / De;
    this.ensureResources(l);
    const d = this.bucketsTarget, u = this.blocksTarget, f = this.boundsTarget;
    if (!d || d.fbo.destroyed || !u || u.fbo.destroyed || !f || f.fbo.destroyed || !this.bucketsCommand || !this.bucketsUniformStore || !this.blocksCommand || !this.blocksUniformStore || !this.finalCommand || !this.finalUniformStore) return;
    this.bucketsUniformStore.setUniforms({
      reduceBoundsBucketsUniforms: {
        pointsTextureSize: s,
        pointsNumber: o,
        bucketGridSize: l,
        dimensions: e.dimensions ?? 2
      }
    }), this.bucketsCommand.setBindings({
      positionsTexture: i,
      exitTexture: n
    });
    const p = t.beginRenderPass({
      framebuffer: d.fbo,
      clearColor: [0, 0, 0, 0]
    });
    this.bucketsCommand.draw(p), p.end(), this.blocksUniformStore.setUniforms({
      reduceBoundsBlocksUniforms: {
        blockSize: De
      }
    }), this.blocksCommand.setBindings({
      partialsTexture: d.texture,
      partialZTexture: d.zTexture
    });
    const m = t.beginRenderPass({
      framebuffer: u.fbo,
      clearColor: [0, 0, 0, 0]
    });
    this.blocksCommand.draw(m), m.end(), this.finalUniformStore.setUniforms({
      reduceBoundsFinalUniforms: {
        partialGridSize: c,
        minExtent: r,
        shiftCellsPerAxis: (a == null ? void 0 : a.cellsPerAxis) ?? 0,
        shiftOffsetX: (a == null ? void 0 : a.offset[0]) ?? 0,
        shiftOffsetY: (a == null ? void 0 : a.offset[1]) ?? 0,
        shiftOffsetZ: (a == null ? void 0 : a.offset[2]) ?? 0
      }
    }), this.finalCommand.setBindings({
      partialsTexture: u.texture,
      partialZTexture: u.zTexture
    });
    const g = t.beginRenderPass({
      framebuffer: f.fbo,
      clearColor: [0, 0, 0, 0]
    });
    this.finalCommand.draw(g), g.end();
  }
  destroy() {
    var e, t, i, n, s, o;
    (e = this.bucketsCommand) == null || e.destroy(), this.bucketsCommand = void 0, (t = this.blocksCommand) == null || t.destroy(), this.blocksCommand = void 0, (i = this.finalCommand) == null || i.destroy(), this.finalCommand = void 0;
    for (const r of [this.bucketsTarget, this.blocksTarget, this.boundsTarget])
      this.destroyTarget(r);
    this.bucketsTarget = void 0, this.blocksTarget = void 0, this.boundsTarget = void 0, (n = this.bucketsUniformStore) == null || n.destroy(), this.bucketsUniformStore = void 0, (s = this.blocksUniformStore) == null || s.destroy(), this.blocksUniformStore = void 0, (o = this.finalUniformStore) == null || o.destroy(), this.finalUniformStore = void 0, this.vertexCoordBuffer && !this.vertexCoordBuffer.destroyed && this.vertexCoordBuffer.destroy(), this.vertexCoordBuffer = void 0;
  }
  ensureResources(e) {
    const { device: t } = this;
    (!this.bucketsTarget || this.bucketsTarget.texture.destroyed || this.bucketsTarget.texture.width !== e) && (this.destroyTarget(this.bucketsTarget), this.bucketsTarget = this.createTarget(e));
    const i = e / De;
    (!this.blocksTarget || this.blocksTarget.texture.destroyed || this.blocksTarget.texture.width !== i) && (this.destroyTarget(this.blocksTarget), this.blocksTarget = this.createTarget(i)), (!this.boundsTarget || this.boundsTarget.texture.destroyed) && (this.boundsTarget = this.createTarget(1, !0)), this.vertexCoordBuffer || (this.vertexCoordBuffer = t.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.bucketsUniformStore || (this.bucketsUniformStore = new z(t, {
      reduceBoundsBucketsUniforms: {
        uniformTypes: {
          pointsTextureSize: "f32",
          pointsNumber: "f32",
          bucketGridSize: "f32",
          dimensions: "f32"
        },
        defaultUniforms: {
          pointsTextureSize: 0,
          pointsNumber: 0,
          bucketGridSize: e,
          dimensions: 2
        }
      }
    })), this.bucketsCommand || (this.bucketsCommand = this.createPass(fn, {
      reduceBoundsBucketsUniforms: this.bucketsUniformStore.getManagedUniformBuffer("reduceBoundsBucketsUniforms")
    })), this.blocksUniformStore || (this.blocksUniformStore = new z(t, {
      reduceBoundsBlocksUniforms: {
        uniformTypes: {
          blockSize: "f32"
        },
        defaultUniforms: {
          blockSize: De
        }
      }
    })), this.blocksCommand || (this.blocksCommand = this.createPass(pn, {
      reduceBoundsBlocksUniforms: this.blocksUniformStore.getManagedUniformBuffer("reduceBoundsBlocksUniforms")
    })), this.finalUniformStore || (this.finalUniformStore = new z(t, {
      reduceBoundsFinalUniforms: {
        uniformTypes: {
          partialGridSize: "f32",
          minExtent: "f32",
          shiftCellsPerAxis: "f32",
          shiftOffsetX: "f32",
          shiftOffsetY: "f32",
          shiftOffsetZ: "f32"
        },
        defaultUniforms: {
          partialGridSize: i,
          minExtent: 1,
          shiftCellsPerAxis: 0,
          shiftOffsetX: 0,
          shiftOffsetY: 0,
          shiftOffsetZ: 0
        }
      }
    })), this.finalCommand || (this.finalCommand = this.createPass(mn, {
      reduceBoundsFinalUniforms: this.finalUniformStore.getManagedUniformBuffer("reduceBoundsFinalUniforms")
    }));
  }
  createTarget(e, t = !1) {
    const i = () => this.device.createTexture({
      width: t ? 2 : e,
      height: e,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER
    }), n = i(), s = t ? void 0 : i(), o = this.device.createFramebuffer({
      width: n.width,
      height: e,
      colorAttachments: s ? [n, s] : [n]
    });
    return { texture: n, zTexture: s, fbo: o };
  }
  destroyTarget(e) {
    e && (e.fbo.destroyed || e.fbo.destroy(), e.texture.destroyed || e.texture.destroy(), e.zTexture && !e.zTexture.destroyed && e.zTexture.destroy());
  }
  createPass(e, t) {
    return new D(this.device, {
      fs: e,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.vertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0
      },
      bindings: t,
      parameters: T
    });
  }
}
const _e = "// @grid-cell", Bt = (
  /* glsl */
  `

uniform highp sampler2D dataBoundsTexture;

ivec2 gridCell(vec2 worldPosition, float cellsPerAxis) {
  vec4 dataBox = texelFetch(dataBoundsTexture, ivec2(0), 0);

  float cellsPerUnit = dataBox.w * cellsPerAxis;
  ivec2 lastCell = ivec2(int(cellsPerAxis) - 1);
  return clamp(ivec2(floor((worldPosition - dataBox.xy) * cellsPerUnit)), ivec2(0), lastCell);
}
ivec3 gridCell(vec3 worldPosition, float cellsPerAxis) {
  vec4 dataBox = texelFetch(dataBoundsTexture, ivec2(0), 0);
  vec3 boxOrigin = vec3(dataBox.xy, texelFetch(dataBoundsTexture, ivec2(1, 0), 0).r);
  return clamp(ivec3(floor((worldPosition - boxOrigin) * (dataBox.w * cellsPerAxis))), ivec3(0), ivec3(int(cellsPerAxis) - 1));
}
`
), Pn = new Set(Bt.replace(/\/\/.*$/gm, "").match(/\b[A-Za-z_]\w*\b/g));
function te(h) {
  if (!h.includes(_e))
    throw new Error(`Shader is missing the "${_e}" marker for the shared grid-cell code`);
  for (const e of h.match(/^[ \t]*#define[ \t]+\w+/gm) ?? []) {
    const t = e.replace(/^[ \t]*#define[ \t]+/, "");
    if (Pn.has(t))
      throw new Error(`Shader macro "${t}" collides with an identifier of the shared grid-cell code`);
  }
  return h.replace(_e, Bt);
}
const ut = 4096, yn = 512, xe = 8, kn = 25e3, ze = (h, e, t) => t && h !== e - 1 ? 2 : 1, bn = 64, Xe = (h) => Math.min(yn, Math.max(8, Math.pow(2, Math.ceil(Math.log2(2 * Math.sqrt(h)))))), ft = (h, e) => 2 * (h / Xe(e)), pt = (h) => Math.min(bn, Math.max(8, Math.pow(2, Math.ceil(Math.log2(2 * Math.cbrt(h)))))), we = 2, Ze = 8, Ut = 64, Cn = 16e5, Tn = 8e5, Dn = 30, W = 16, _t = (h, e, t, i) => {
  const n = i ? Math.ceil(Math.log2(h)) : Math.floor(Math.log2(h));
  return Math.min(t, Math.max(e, Math.pow(2, n)));
}, zn = (h, e) => _t((e ? Tn : Cn) / Math.max(1, h), Ze, Ut, !1), wn = (h) => _t(Math.max(1, h), Ze, Ut, !0);
class Fn extends Y {
  constructor() {
    super(...arguments), this.levels = 0, this.levelTargets = /* @__PURE__ */ new Map(), this.levels3D = 0, this.levelTargets3D = /* @__PURE__ */ new Map(), this.occupancyTick = 0;
  }
  /** Small graphs skip the grid + Monte-Carlo machinery entirely (see BRUTE_FORCE_MAX_POINTS). */
  get usesAllPairs() {
    return (this.data.pointsNumber ?? 0) <= ut;
  }
  /**
   * Peeling passes per tick, i.e. layers in the slot array. The slots live in
   * one sampler2DArray layer each and the force pass loops over a slotCount
   * uniform, so a changed value reallocates the arrays on the next tick. The
   * configured count when there is one; otherwise the measured want, capped
   * by what the size affords (see MIN_AUTO_SLOTS), and the floor before the
   * first measurement lands.
   */
  get nearFieldSlotCount() {
    const e = this.config.simulationRepulsionSamples;
    return e !== void 0 ? e : Math.min(this.autoSlotCount ?? Ze, zn(this.data.pointsNumber ?? 0, this.store.is3D));
  }
  get usesAutoSlotCount() {
    return this.config.simulationRepulsionSamples === void 0;
  }
  get preciseFarField() {
    const e = this.config.simulationRepulsionQuality;
    return e === We.Precise ? !0 : e === We.Fast ? !1 : !this.store.is3D && (this.data.pointsNumber ?? 0) <= kn;
  }
  create() {
    var o, r, a, l, c;
    const { device: e, store: t } = this;
    if (!t.pointsTextureSize) return;
    (o = this.occupancyReadback) == null || o.cancel(), this.occupancyTick = 0, this.autoSlotCount = void 0, this.proposedSlotCount = void 0, t.is3D ? (this.destroyLevelTargets(), this.levels = 0, this.createLevels3D()) : (this.destroyLevelTargets3D(), this.levels3D = 0, this.usesAllPairs ? (this.destroyLevelTargets(), this.levels = 0) : this.createLevels());
    const i = t.pointsTextureSize * t.pointsTextureSize, n = new Float32Array(i * 4);
    for (let d = 0; d < i; ++d)
      n[d * 4] = t.getRandomFloat(-1, 1) * 1e-5, n[d * 4 + 1] = t.getRandomFloat(-1, 1) * 1e-5, n[d * 4 + 2] = t.getRandomFloat(-1, 1) * 1e-5;
    if ((!this.randomValuesTexture || this.randomValuesTexture.destroyed || this.randomValuesTexture.width !== t.pointsTextureSize || this.randomValuesTexture.height !== t.pointsTextureSize) && (this.randomValuesTexture && !this.randomValuesTexture.destroyed && this.randomValuesTexture.destroy(), this.randomValuesTexture = e.createTexture({
      width: t.pointsTextureSize,
      height: t.pointsTextureSize,
      format: "rgba32float",
      usage: S.SAMPLE | S.COPY_DST
    })), this.randomValuesTexture.copyImageData({
      data: n,
      bytesPerRow: C("rgba32float", t.pointsTextureSize),
      mipLevel: 0,
      x: 0,
      y: 0
    }), !this.pointIndices || this.previousPointsTextureSize !== t.pointsTextureSize) {
      this.pointIndices && !this.pointIndices.destroyed && this.pointIndices.destroy();
      const d = be(t.pointsTextureSize);
      this.pointIndices = e.createBuffer({
        data: d,
        usage: P.VERTEX | P.COPY_DST
      }), (r = this.calculateLevelsCommand) == null || r.setAttributes({
        pointIndices: this.pointIndices
      }), (a = this.calculateLevels3DCommand) == null || a.setAttributes({
        pointIndices: this.pointIndices
      }), (l = this.buildNearFieldSlotsCommand) == null || l.setAttributes({
        pointIndices: this.pointIndices
      }), (c = this.buildNearFieldSlots3DCommand) == null || c.setAttributes({
        pointIndices: this.pointIndices
      });
    }
    this.previousPointsTextureSize = t.pointsTextureSize, this.previousPointsNumber = this.data.pointsNumber;
  }
  initPrograms() {
    const { device: e, store: t, data: i, points: n } = this;
    if (!(!i.pointsNumber || !n || !t.pointsTextureSize)) {
      if (this.forceVertexCoordBuffer || (this.forceVertexCoordBuffer = e.createBuffer({
        data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
      })), this.calculateLevelsUniformStore || (this.calculateLevelsUniformStore = new z(e, {
        calculateLevelsPreciseUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            levelGridSize: "f32",
            cellSize: "f32"
          },
          defaultUniforms: {
            levelGridSize: 0,
            cellSize: 0
          }
        }
      })), this.calculateLevelsCommand || (this.calculateLevelsCommand = new D(e, {
        fs: ct,
        vs: te(tn),
        topology: "point-list",
        vertexCount: i.pointsNumber,
        attributes: {
          ...this.pointIndices && { pointIndices: this.pointIndices }
        },
        bufferLayout: [
          { name: "pointIndices", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          // Create uniform buffer binding
          // Update it later by calling uniformStore.setUniforms()
          calculateLevelsPreciseUniforms: this.calculateLevelsUniformStore.getManagedUniformBuffer("calculateLevelsPreciseUniforms")
          // All texture bindings will be set dynamically in drawLevels() method
        },
        parameters: {
          ...T,
          blend: !0,
          blendColorOperation: "add",
          blendColorSrcFactor: "one",
          blendColorDstFactor: "one",
          blendAlphaOperation: "add",
          blendAlphaSrcFactor: "one",
          blendAlphaDstFactor: "one",
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      })), this.forceLevelUniformStore || (this.forceLevelUniformStore = new z(e, {
        forceLevelPreciseUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            levelGridSize: "f32",
            cellSize: "f32",
            isFirstLevel: "f32",
            alpha: "f32",
            repulsion: "f32",
            shellRadius: "f32",
            parentShellRadius: "f32"
          },
          defaultUniforms: {
            levelGridSize: 0,
            cellSize: 0,
            isFirstLevel: 0,
            alpha: t.alpha,
            repulsion: this.config.simulationRepulsion,
            shellRadius: 1,
            parentShellRadius: 0
          }
        }
      })), this.forceLevelCommand || (this.forceLevelCommand = new D(e, {
        fs: te(sn),
        vs: U,
        topology: "triangle-strip",
        vertexCount: 4,
        attributes: {
          vertexCoord: this.forceVertexCoordBuffer
        },
        bufferLayout: [
          { name: "vertexCoord", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          // Create uniform buffer binding
          // Update it later by calling uniformStore.setUniforms()
          forceLevelPreciseUniforms: this.forceLevelUniformStore.getManagedUniformBuffer("forceLevelPreciseUniforms")
          // All texture bindings will be set dynamically in drawForces() method
        },
        parameters: {
          ...T,
          blend: !0,
          blendColorOperation: "add",
          blendColorSrcFactor: "one",
          blendColorDstFactor: "one",
          blendAlphaOperation: "add",
          blendAlphaSrcFactor: "one",
          blendAlphaDstFactor: "one",
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      })), this.buildNearFieldSlotsUniformStore || (this.buildNearFieldSlotsUniformStore = new z(e, {
        buildNearFieldSlotsUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            pointsTextureSize: "f32",
            levelGridSize: "f32",
            cellSize: "f32",
            hasPreviousSlot: "f32",
            randomSeed: "f32",
            previousLayer: "f32"
          },
          defaultUniforms: {
            pointsTextureSize: t.pointsTextureSize,
            levelGridSize: 0,
            cellSize: 0,
            hasPreviousSlot: 0,
            randomSeed: 0,
            previousLayer: 0
          }
        }
      })), this.buildNearFieldSlotsCommand || (this.buildNearFieldSlotsCommand = new D(e, {
        fs: He,
        vs: te(ln),
        topology: "point-list",
        vertexCount: i.pointsNumber,
        attributes: {
          ...this.pointIndices && { pointIndices: this.pointIndices }
        },
        bufferLayout: [
          { name: "pointIndices", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          buildNearFieldSlotsUniforms: this.buildNearFieldSlotsUniformStore.getManagedUniformBuffer("buildNearFieldSlotsUniforms")
          // All texture bindings will be set dynamically in drawNearFieldSlots() method
        },
        parameters: {
          ...T,
          blend: !1,
          depthWriteEnabled: !0,
          depthCompare: "less"
        }
      })), this.forceNearFieldUniformStore || (this.forceNearFieldUniformStore = new z(e, {
        forceNearFieldUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            pointsTextureSize: "f32",
            levelGridSize: "f32",
            maxStep: "f32",
            alpha: "f32",
            repulsion: "f32",
            slotCount: "f32"
          },
          defaultUniforms: {
            pointsTextureSize: t.pointsTextureSize,
            levelGridSize: 0,
            maxStep: 0,
            alpha: t.alpha,
            repulsion: this.config.simulationRepulsion,
            slotCount: 0
          }
        }
      })), this.forceNearFieldCommand || (this.forceNearFieldCommand = new D(e, {
        fs: te(rn),
        vs: U,
        topology: "triangle-strip",
        vertexCount: 4,
        attributes: {
          vertexCoord: this.forceVertexCoordBuffer
        },
        bufferLayout: [
          { name: "vertexCoord", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          // Create uniform buffer binding
          // Update it later by calling uniformStore.setUniforms()
          forceNearFieldUniforms: this.forceNearFieldUniformStore.getManagedUniformBuffer("forceNearFieldUniforms")
          // All texture bindings will be set dynamically in drawForces() method
        },
        parameters: {
          ...T,
          blend: !0,
          blendColorOperation: "add",
          blendColorSrcFactor: "one",
          blendColorDstFactor: "one",
          blendAlphaOperation: "add",
          blendAlphaSrcFactor: "one",
          blendAlphaDstFactor: "one",
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      })), this.occupancyUniformStore || (this.occupancyUniformStore = new z(e, {
        occupancyUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            levelTextureWidth: "f32",
            levelTextureHeight: "f32",
            blockWidth: "f32",
            blockHeight: "f32"
          },
          defaultUniforms: {
            levelTextureWidth: 0,
            levelTextureHeight: 0,
            blockWidth: 0,
            blockHeight: 0
          }
        }
      })), this.occupancyCommand || (this.occupancyCommand = new D(e, {
        fs: un,
        vs: U,
        topology: "triangle-strip",
        vertexCount: 4,
        attributes: {
          vertexCoord: this.forceVertexCoordBuffer
        },
        bufferLayout: [
          { name: "vertexCoord", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          occupancyUniforms: this.occupancyUniformStore.getManagedUniformBuffer("occupancyUniforms")
          // levelTexture is bound per measurement in measureOccupancy()
        },
        parameters: {
          ...T,
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      })), !this.occupancyTarget || this.occupancyTarget.texture.destroyed) {
        const s = e.createTexture({
          width: W,
          height: W,
          format: "rgba32float",
          usage: S.SAMPLE | S.RENDER
        }), o = e.createFramebuffer({
          width: W,
          height: W,
          colorAttachments: [s]
        });
        this.occupancyTarget = { texture: s, fbo: o };
      }
      !t.is3D && this.usesAllPairs && (this.bruteForce2DUniformStore || (this.bruteForce2DUniformStore = new z(e, {
        forceBruteForceUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            pointsTextureSize: "f32",
            pointsNumber: "f32",
            alpha: "f32",
            repulsion: "f32",
            maxStep: "f32"
          },
          defaultUniforms: {
            pointsTextureSize: t.pointsTextureSize,
            pointsNumber: i.pointsNumber,
            alpha: t.alpha,
            repulsion: this.config.simulationRepulsion,
            maxStep: 0
          }
        }
      })), this.bruteForce2DCommand || (this.bruteForce2DCommand = new D(e, {
        fs: hn,
        vs: U,
        topology: "triangle-strip",
        vertexCount: 4,
        attributes: {
          vertexCoord: this.forceVertexCoordBuffer
        },
        bufferLayout: [
          { name: "vertexCoord", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          forceBruteForceUniforms: this.bruteForce2DUniformStore.getManagedUniformBuffer("forceBruteForceUniforms")
        },
        parameters: {
          ...T,
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      }))), t.is3D && (this.bruteForce3DUniformStore || (this.bruteForce3DUniformStore = new z(e, {
        forceBruteForceUniforms: {
          uniformTypes: {
            pointsTextureSize: "f32",
            pointsNumber: "f32",
            alpha: "f32",
            repulsion: "f32"
          },
          defaultUniforms: {
            pointsTextureSize: t.pointsTextureSize,
            pointsNumber: i.pointsNumber,
            alpha: t.alpha,
            repulsion: this.config.simulationRepulsion
          }
        }
      })), this.bruteForce3DCommand || (this.bruteForce3DCommand = new D(e, {
        fs: cn,
        vs: U,
        topology: "triangle-strip",
        vertexCount: 4,
        attributes: {
          vertexCoord: this.forceVertexCoordBuffer
        },
        bufferLayout: [
          { name: "vertexCoord", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          forceBruteForceUniforms: this.bruteForce3DUniformStore.getManagedUniformBuffer("forceBruteForceUniforms")
          // All texture bindings will be set dynamically in drawForcesBruteForce3D() method
        },
        parameters: {
          ...T,
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      })), this.calculateLevels3DUniformStore || (this.calculateLevels3DUniformStore = new z(e, {
        calculateLevels3DUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            pointsTextureSize: "f32",
            levelGridSize: "f32",
            cellSize: "f32",
            tilesPerRow: "f32",
            levelTextureWidth: "f32",
            levelTextureHeight: "f32"
          },
          defaultUniforms: {
            pointsTextureSize: t.pointsTextureSize,
            levelGridSize: 0,
            cellSize: 0,
            tilesPerRow: 0,
            levelTextureWidth: 0,
            levelTextureHeight: 0
          }
        }
      })), this.calculateLevels3DCommand || (this.calculateLevels3DCommand = new D(e, {
        fs: ct,
        vs: te(nn),
        topology: "point-list",
        vertexCount: i.pointsNumber,
        attributes: {
          ...this.pointIndices && { pointIndices: this.pointIndices }
        },
        bufferLayout: [
          { name: "pointIndices", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          calculateLevels3DUniforms: this.calculateLevels3DUniformStore.getManagedUniformBuffer("calculateLevels3DUniforms")
          // All texture bindings will be set dynamically in drawLevels3D() method
        },
        parameters: {
          ...T,
          blend: !0,
          blendColorOperation: "add",
          blendColorSrcFactor: "one",
          blendColorDstFactor: "one",
          blendAlphaOperation: "add",
          blendAlphaSrcFactor: "one",
          blendAlphaDstFactor: "one",
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      })), this.forceLevel3DUniformStore || (this.forceLevel3DUniformStore = new z(e, {
        forceLevel3DUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            levelGridSize: "f32",
            cellSize: "f32",
            tilesPerRow: "f32",
            isFirstLevel: "f32",
            alpha: "f32",
            repulsion: "f32",
            shellRadius: "f32",
            parentShellRadius: "f32"
          },
          defaultUniforms: {
            levelGridSize: 0,
            cellSize: 0,
            tilesPerRow: 0,
            isFirstLevel: 0,
            alpha: t.alpha,
            repulsion: this.config.simulationRepulsion,
            shellRadius: 1,
            parentShellRadius: 0
          }
        }
      })), this.forceLevel3DCommand || (this.forceLevel3DCommand = new D(e, {
        fs: te(on),
        vs: U,
        topology: "triangle-strip",
        vertexCount: 4,
        attributes: {
          vertexCoord: this.forceVertexCoordBuffer
        },
        bufferLayout: [
          { name: "vertexCoord", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          forceLevel3DUniforms: this.forceLevel3DUniformStore.getManagedUniformBuffer("forceLevel3DUniforms")
          // All texture bindings will be set dynamically in drawForcesOctree3D() method
        },
        parameters: {
          ...T,
          blend: !0,
          blendColorOperation: "add",
          blendColorSrcFactor: "one",
          blendColorDstFactor: "one",
          blendAlphaOperation: "add",
          blendAlphaSrcFactor: "one",
          blendAlphaDstFactor: "one",
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      })), this.buildNearFieldSlots3DUniformStore || (this.buildNearFieldSlots3DUniformStore = new z(e, {
        buildNearFieldSlots3DUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            pointsTextureSize: "f32",
            levelGridSize: "f32",
            cellSize: "f32",
            tilesPerRow: "f32",
            levelTextureWidth: "f32",
            levelTextureHeight: "f32",
            hasPreviousSlot: "f32",
            randomSeed: "f32",
            previousLayer: "f32"
          },
          defaultUniforms: {
            pointsTextureSize: t.pointsTextureSize,
            levelGridSize: 0,
            cellSize: 0,
            tilesPerRow: 0,
            levelTextureWidth: 0,
            levelTextureHeight: 0,
            hasPreviousSlot: 0,
            randomSeed: 0,
            previousLayer: 0
          }
        }
      })), this.buildNearFieldSlots3DCommand || (this.buildNearFieldSlots3DCommand = new D(e, {
        fs: He,
        vs: te(dn),
        topology: "point-list",
        vertexCount: i.pointsNumber,
        attributes: {
          ...this.pointIndices && { pointIndices: this.pointIndices }
        },
        bufferLayout: [
          { name: "pointIndices", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          buildNearFieldSlots3DUniforms: this.buildNearFieldSlots3DUniformStore.getManagedUniformBuffer("buildNearFieldSlots3DUniforms")
          // All texture bindings will be set dynamically in drawNearFieldSlots3D() method
        },
        parameters: {
          ...T,
          blend: !1,
          depthWriteEnabled: !0,
          depthCompare: "less"
        }
      })), this.forceNearField3DUniformStore || (this.forceNearField3DUniformStore = new z(e, {
        forceNearField3DUniforms: {
          uniformTypes: {
            // Order MUST match shader declaration order (std140 layout)
            pointsTextureSize: "f32",
            levelGridSize: "f32",
            cellSize: "f32",
            tilesPerRow: "f32",
            alpha: "f32",
            repulsion: "f32",
            slotCount: "f32"
          },
          defaultUniforms: {
            pointsTextureSize: t.pointsTextureSize,
            levelGridSize: 0,
            cellSize: 0,
            tilesPerRow: 0,
            alpha: t.alpha,
            repulsion: this.config.simulationRepulsion,
            slotCount: 0
          }
        }
      })), this.forceNearField3DCommand || (this.forceNearField3DCommand = new D(e, {
        fs: te(an),
        vs: U,
        topology: "triangle-strip",
        vertexCount: 4,
        attributes: {
          vertexCoord: this.forceVertexCoordBuffer
        },
        bufferLayout: [
          { name: "vertexCoord", format: "float32x2" }
        ],
        defines: {
          USE_UNIFORM_BUFFERS: !0
        },
        bindings: {
          forceNearField3DUniforms: this.forceNearField3DUniformStore.getManagedUniformBuffer("forceNearField3DUniforms")
          // All texture bindings will be set dynamically in drawForcesOctree3D() method
        },
        parameters: {
          ...T,
          blend: !0,
          blendColorOperation: "add",
          blendColorSrcFactor: "one",
          blendColorDstFactor: "one",
          blendAlphaOperation: "add",
          blendAlphaSrcFactor: "one",
          blendAlphaDstFactor: "one",
          depthWriteEnabled: !1,
          depthCompare: "always"
        }
      })));
    }
  }
  run() {
    var t, i;
    if (this.store.pointsTextureSize !== this.previousPointsTextureSize || this.data.pointsNumber !== this.previousPointsNumber)
      return;
    if (!this.usesAllPairs) {
      const n = (t = this.points) == null ? void 0 : t.previousPositionTexture, s = (i = this.points) == null ? void 0 : i.exitTexture;
      if (!n || !s) return;
      this.dataBounds || (this.dataBounds = new Sn(this.device)), this.dataBounds.run({
        positionsTexture: n,
        exitTexture: s,
        pointsTextureSize: this.store.pointsTextureSize,
        pointsNumber: this.data.pointsNumber,
        dimensions: this.store.is3D ? 3 : 2,
        minExtent: (this.store.is3D ? pt(this.data.pointsNumber) : Xe(this.data.pointsNumber)) * 0.25,
        originShift: {
          cellsPerAxis: xe,
          offset: [this.store.getRandomFloat(0, 1), this.store.getRandomFloat(0, 1), this.store.getRandomFloat(0, 1)]
        }
      });
      const o = this.dataBounds.texture;
      if (!o) return;
      for (const r of [
        this.calculateLevelsCommand,
        this.forceLevelCommand,
        this.buildNearFieldSlotsCommand,
        this.forceNearFieldCommand,
        this.calculateLevels3DCommand,
        this.forceLevel3DCommand,
        this.buildNearFieldSlots3DCommand,
        this.forceNearField3DCommand
      ])
        r == null || r.setBindings({ dataBoundsTexture: o });
    }
    if (this.store.is3D) {
      if (!this.usesAllPairs) {
        this.collectOccupancy(), this.nearField3D && this.nearField3D.count !== this.nearFieldSlotCount && this.createLevels3D();
        const n = this.levelTargets3D.get(this.levels3D - 1);
        if (n && this.nearField3D) {
          this.drawLevels3D(), this.measureOccupancy(n.texture, n.width, n.height), this.drawNearFieldSlots3D(), this.drawForcesOctree3D();
          return;
        }
      }
      this.drawForcesBruteForce3D();
      return;
    }
    if (this.usesAllPairs) {
      this.drawForcesBruteForce2D();
      return;
    }
    this.collectOccupancy(), this.nearField && this.nearField.count !== this.nearFieldSlotCount && this.createLevels();
    const e = this.levelTargets.get(this.levels - 1);
    !e || !this.nearField || (this.drawLevels(), this.measureOccupancy(e.texture, e.gridSize, e.gridSize), this.drawNearFieldSlots(), this.drawForces());
  }
  /**
   * While the slot count is automatic: every OCCUPANCY_INTERVAL steps (and on
   * the first), reduces the finest level just aggregated into block statistics
   * and starts a non-blocking read of them. Skipped while a previous read is
   * still in flight.
   */
  measureOccupancy(e, t, i) {
    var l;
    const { device: n } = this;
    if (!this.usesAutoSlotCount) return;
    const s = this.occupancyTick;
    if (this.occupancyTick += 1, s % Dn !== 0 || !this.occupancyCommand || !this.occupancyUniformStore || !this.occupancyTarget || this.occupancyTarget.fbo.destroyed || e.destroyed || (l = this.occupancyReadback) != null && l.inFlight) return;
    const o = n.gl, r = this.occupancyTarget.fbo.handle;
    if (!o || !r) return;
    this.occupancyUniformStore.setUniforms({
      occupancyUniforms: {
        levelTextureWidth: t,
        levelTextureHeight: i,
        blockWidth: Math.ceil(t / W),
        blockHeight: Math.ceil(i / W)
      }
    }), this.occupancyCommand.setBindings({ levelTexture: e });
    const a = n.beginRenderPass({
      framebuffer: this.occupancyTarget.fbo,
      clearColor: [0, 0, 0, 0]
    });
    this.occupancyCommand.draw(a), a.end(), this.occupancyReadback || (this.occupancyReadback = new ae(o, W * W * 4)), this.occupancyReadback.issue(r, 0, 0, W, W);
  }
  /**
   * Collects a finished occupancy read, if one has finished, and turns it into
   * the automatic slot count: the power of two at or above the occupancy a
   * typical point experiences, Σ count² / Σ count over all finest cells. The
   * first measurement applies at once; later ones take two in a row that agree.
   * The result is only a want — nearFieldSlotCount caps it by the size budget.
   */
  collectOccupancy() {
    var s;
    const e = (s = this.occupancyReadback) == null ? void 0 : s.poll();
    if (!e) return;
    let t = 0, i = 0;
    for (let o = 0; o < W * W; o += 1)
      t += e[o * 4 + 1], i += e[o * 4 + 2];
    if (t <= 0) return;
    const n = wn(i / t);
    this.autoSlotCount === void 0 || n === this.proposedSlotCount ? (this.autoSlotCount = n, this.proposedSlotCount = void 0) : n !== this.autoSlotCount ? this.proposedSlotCount = n : this.proposedSlotCount = void 0;
  }
  /**
   * Destruction order matters
   * Models -> Framebuffers -> Textures -> UniformStores -> Buffers
   */
  destroy() {
    var e, t, i, n, s, o, r, a, l, c, d, u, f, p, m, g, v, x, k, b, I, A, w, R;
    (e = this.dataBounds) == null || e.destroy(), this.dataBounds = void 0, (t = this.calculateLevelsCommand) == null || t.destroy(), this.calculateLevelsCommand = void 0, (i = this.forceLevelCommand) == null || i.destroy(), this.forceLevelCommand = void 0, (n = this.buildNearFieldSlotsCommand) == null || n.destroy(), this.buildNearFieldSlotsCommand = void 0, (s = this.forceNearFieldCommand) == null || s.destroy(), this.forceNearFieldCommand = void 0, (o = this.bruteForce2DCommand) == null || o.destroy(), this.bruteForce2DCommand = void 0, (r = this.bruteForce3DCommand) == null || r.destroy(), this.bruteForce3DCommand = void 0, (a = this.calculateLevels3DCommand) == null || a.destroy(), this.calculateLevels3DCommand = void 0, (l = this.forceLevel3DCommand) == null || l.destroy(), this.forceLevel3DCommand = void 0, (c = this.buildNearFieldSlots3DCommand) == null || c.destroy(), this.buildNearFieldSlots3DCommand = void 0, (d = this.forceNearField3DCommand) == null || d.destroy(), this.forceNearField3DCommand = void 0, (u = this.occupancyCommand) == null || u.destroy(), this.occupancyCommand = void 0, (f = this.occupancyReadback) == null || f.destroy(), this.occupancyReadback = void 0, this.destroyLevelTargets(), this.occupancyTarget && (this.occupancyTarget.fbo.destroyed || this.occupancyTarget.fbo.destroy(), this.occupancyTarget.texture.destroyed || this.occupancyTarget.texture.destroy(), this.occupancyTarget = void 0), this.randomValuesTexture && !this.randomValuesTexture.destroyed && this.randomValuesTexture.destroy(), this.randomValuesTexture = void 0, this.destroyLevelTargets3D(), (p = this.calculateLevelsUniformStore) == null || p.destroy(), this.calculateLevelsUniformStore = void 0, (m = this.forceLevelUniformStore) == null || m.destroy(), this.forceLevelUniformStore = void 0, (g = this.buildNearFieldSlotsUniformStore) == null || g.destroy(), this.buildNearFieldSlotsUniformStore = void 0, (v = this.forceNearFieldUniformStore) == null || v.destroy(), this.forceNearFieldUniformStore = void 0, (x = this.bruteForce2DUniformStore) == null || x.destroy(), this.bruteForce2DUniformStore = void 0, (k = this.bruteForce3DUniformStore) == null || k.destroy(), this.bruteForce3DUniformStore = void 0, (b = this.calculateLevels3DUniformStore) == null || b.destroy(), this.calculateLevels3DUniformStore = void 0, (I = this.forceLevel3DUniformStore) == null || I.destroy(), this.forceLevel3DUniformStore = void 0, (A = this.buildNearFieldSlots3DUniformStore) == null || A.destroy(), this.buildNearFieldSlots3DUniformStore = void 0, (w = this.occupancyUniformStore) == null || w.destroy(), this.occupancyUniformStore = void 0, (R = this.forceNearField3DUniformStore) == null || R.destroy(), this.forceNearField3DUniformStore = void 0, this.pointIndices && !this.pointIndices.destroyed && this.pointIndices.destroy(), this.pointIndices = void 0, this.forceVertexCoordBuffer && !this.forceVertexCoordBuffer.destroyed && this.forceVertexCoordBuffer.destroy(), this.forceVertexCoordBuffer = void 0;
  }
  drawForcesBruteForce3D() {
    const { device: e, store: t, data: i, points: n } = this;
    if (!n || !this.bruteForce3DCommand || !this.bruteForce3DUniformStore || !n.previousPositionTexture || n.previousPositionTexture.destroyed || !this.randomValuesTexture || this.randomValuesTexture.destroyed || !n.velocityFbo || n.velocityFbo.destroyed) return;
    this.bruteForce3DUniformStore.setUniforms({
      forceBruteForceUniforms: {
        pointsTextureSize: t.pointsTextureSize ?? 0,
        pointsNumber: i.pointsNumber ?? 0,
        alpha: t.alpha,
        repulsion: this.config.simulationRepulsion
      }
    }), this.bruteForce3DCommand.setBindings({
      positionsTexture: n.previousPositionTexture,
      randomValues: this.randomValuesTexture
    });
    const s = e.beginRenderPass({
      framebuffer: n.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.bruteForce3DCommand.draw(s), s.end();
  }
  /**
   * The small-graph 2D path: a single exact all-pairs pass into the velocity FBO.
   * Replaces the pyramid + near-field passes at or below BRUTE_FORCE_MAX_POINTS.
   */
  drawForcesBruteForce2D() {
    const { device: e, store: t, data: i, points: n } = this;
    if (!n || !this.bruteForce2DCommand || !this.bruteForce2DUniformStore || !n.previousPositionTexture || n.previousPositionTexture.destroyed || !n.exitTexture || n.exitTexture.destroyed || !this.randomValuesTexture || this.randomValuesTexture.destroyed || !n.velocityFbo || n.velocityFbo.destroyed || !i.pointsNumber) return;
    this.bruteForce2DUniformStore.setUniforms({
      forceBruteForceUniforms: {
        pointsTextureSize: t.pointsTextureSize ?? 0,
        pointsNumber: i.pointsNumber,
        alpha: t.alpha,
        repulsion: this.config.simulationRepulsion,
        // The near-field pass's per-tick bound and the shader's near/far split
        // radius, computed from the finest cell size the grid path would use
        // at this point count.
        maxStep: ft(t.adjustedSpaceSize, i.pointsNumber)
      }
    }), this.bruteForce2DCommand.setBindings({
      positionsTexture: n.previousPositionTexture,
      randomValues: this.randomValuesTexture,
      exitTexture: n.exitTexture
    });
    const s = e.beginRenderPass({
      framebuffer: n.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.bruteForce2DCommand.draw(s), s.end();
  }
  /** Aggregates points into every octree level texture (mirrors drawLevels). */
  drawLevels3D() {
    const { device: e, store: t, data: i, points: n } = this;
    if (n && !(!this.calculateLevels3DCommand || !this.calculateLevels3DUniformStore) && !(!n.previousPositionTexture || n.previousPositionTexture.destroyed) && !(!n.exitTexture || n.exitTexture.destroyed) && i.pointsNumber && this.pointIndices)
      for (let s = 0; s < this.levels3D; s += 1) {
        const o = this.levelTargets3D.get(s);
        if (!o || o.fbo.destroyed || o.texture.destroyed) continue;
        this.calculateLevels3DUniformStore.setUniforms({
          calculateLevels3DUniforms: {
            pointsTextureSize: t.pointsTextureSize ?? 0,
            levelGridSize: o.gridSize,
            // Computed per level from the space size so the power-of-two halving
            // chain stays bit-exact between levels (the coverage invariant relies on it).
            cellSize: t.adjustedSpaceSize / o.gridSize,
            tilesPerRow: o.tilesPerRow,
            levelTextureWidth: o.width,
            levelTextureHeight: o.height
          }
        }), this.calculateLevels3DCommand.setVertexCount(i.pointsNumber), this.calculateLevels3DCommand.setBindings({
          positionsTexture: n.previousPositionTexture,
          exitTexture: n.exitTexture
        });
        const r = e.beginRenderPass({
          framebuffer: o.fbo,
          clearColor: [0, 0, 0, 0]
        });
        this.calculateLevels3DCommand.draw(r), r.end();
      }
  }
  /**
   * Octree repulsion: one additive pass per level into the velocity FBO, then the
   * near-field pass reading the finest level (mirrors drawForces).
   */
  drawForcesOctree3D() {
    const { device: e, store: t, points: i } = this;
    if (!i || !this.forceLevel3DCommand || !this.forceLevel3DUniformStore || !this.forceNearField3DCommand || !this.forceNearField3DUniformStore) return;
    const n = this.nearField3D;
    if (!n || n.arrays.some((r) => r.destroyed) || !i.previousPositionTexture || i.previousPositionTexture.destroyed || !this.randomValuesTexture || this.randomValuesTexture.destroyed || !i.velocityFbo || i.velocityFbo.destroyed) return;
    const s = this.preciseFarField, o = e.beginRenderPass({
      framebuffer: i.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    for (let r = 0; r < this.levels3D; r += 1) {
      const a = this.levelTargets3D.get(r);
      if (!a || a.texture.destroyed) continue;
      const l = t.adjustedSpaceSize / a.gridSize;
      this.forceLevel3DUniformStore.setUniforms({
        forceLevel3DUniforms: {
          levelGridSize: a.gridSize,
          cellSize: l,
          tilesPerRow: a.tilesPerRow,
          isFirstLevel: r === 0 ? 1 : 0,
          shellRadius: ze(r, this.levels3D, s),
          parentShellRadius: r === 0 ? 0 : ze(r - 1, this.levels3D, s),
          alpha: t.alpha,
          repulsion: this.config.simulationRepulsion
        }
      }), this.forceLevel3DCommand.setBindings({
        positionsTexture: i.previousPositionTexture,
        levelTexture: a.texture
      }), this.forceLevel3DCommand.draw(o), r === this.levels3D - 1 && (this.forceNearField3DUniformStore.setUniforms({
        forceNearField3DUniforms: {
          pointsTextureSize: t.pointsTextureSize ?? 0,
          levelGridSize: a.gridSize,
          cellSize: l,
          tilesPerRow: a.tilesPerRow,
          alpha: t.alpha,
          repulsion: this.config.simulationRepulsion,
          slotCount: n.count
        }
      }), this.forceNearField3DCommand.setBindings({
        positionsTexture: i.previousPositionTexture,
        levelTexture: a.texture,
        randomValues: this.randomValuesTexture,
        slotsEven: n.arrays[0],
        slotsOdd: n.arrays[1]
      }), this.forceNearField3DCommand.draw(o));
    }
    o.end();
  }
  /**
   * Rebuilds the octree near-field point slots for this tick: one depth-peeling
   * pass per slot over the points, each capturing the eligible point with the
   * smallest per-tick random hash per finest-level cell (see
   * build-nearfield-slots-3d.vert). Re-seeded every tick so dense cells rotate all
   * their points through exact pairwise treatment. See peelNearFieldSlots.
   */
  drawNearFieldSlots3D() {
    const { store: e, data: t, points: i } = this;
    if (!i || !this.buildNearFieldSlots3DCommand || !this.buildNearFieldSlots3DUniformStore || !i.previousPositionTexture || i.previousPositionTexture.destroyed || !i.exitTexture || i.exitTexture.destroyed || !t.pointsNumber || !this.pointIndices || !this.nearField3D) return;
    const n = this.levelTargets3D.get(this.levels3D - 1);
    if (!n || n.texture.destroyed) return;
    const s = e.getRandomFloat(0, 1), o = this.buildNearFieldSlots3DUniformStore;
    this.peelNearFieldSlots(this.nearField3D, this.buildNearFieldSlots3DCommand, (r, a) => {
      o.setUniforms({
        buildNearFieldSlots3DUniforms: {
          pointsTextureSize: e.pointsTextureSize ?? 0,
          levelGridSize: n.gridSize,
          cellSize: e.adjustedSpaceSize / n.gridSize,
          tilesPerRow: n.tilesPerRow,
          levelTextureWidth: n.width,
          levelTextureHeight: n.height,
          hasPreviousSlot: r,
          // The seed is shared by all slots of one tick — peeling relies on a
          // consistent hash ordering across the passes.
          randomSeed: s,
          previousLayer: a
        }
      });
    });
  }
  /**
   * Rebuilds the 2D near-field point slots for this tick: one depth-peeling
   * pass per slot over the points, each capturing the eligible point with the
   * smallest per-tick random hash per finest-level cell (see
   * build-nearfield-slots.vert). Re-seeded every tick so dense cells rotate all
   * their points through exact pairwise treatment. See peelNearFieldSlots.
   */
  drawNearFieldSlots() {
    const { store: e, data: t, points: i } = this;
    if (!i || !this.buildNearFieldSlotsCommand || !this.buildNearFieldSlotsUniformStore || !i.previousPositionTexture || i.previousPositionTexture.destroyed || !i.exitTexture || i.exitTexture.destroyed || !t.pointsNumber || !this.pointIndices || !this.nearField) return;
    const n = this.levelTargets.get(this.levels - 1);
    if (!n || n.texture.destroyed) return;
    const s = e.getRandomFloat(0, 1), o = this.buildNearFieldSlotsUniformStore;
    this.peelNearFieldSlots(this.nearField, this.buildNearFieldSlotsCommand, (r, a) => {
      o.setUniforms({
        buildNearFieldSlotsUniforms: {
          pointsTextureSize: e.pointsTextureSize ?? 0,
          levelGridSize: n.gridSize,
          cellSize: e.adjustedSpaceSize / n.gridSize,
          hasPreviousSlot: r,
          // The seed is shared by all slots of one tick — peeling relies on a
          // consistent hash ordering across the passes.
          randomSeed: s,
          previousLayer: a
        }
      });
    });
  }
  /**
   * The peeling loop shared by 2D and 3D: pass k draws into its layer of one
   * slot array while reading pass k−1's layer of the other (see NearFieldSlots).
   * `setUniforms` is called before every pass with the `hasPreviousSlot` flag
   * and the layer pass k−1 lives in.
   */
  peelNearFieldSlots(e, t, i) {
    const { device: n, data: s, points: o } = this;
    if (!(!(o != null && o.previousPositionTexture) || !o.exitTexture || !s.pointsNumber) && !e.arrays.some((r) => r.destroyed))
      for (let r = 0; r < e.count; r += 1) {
        const a = e.fbos[r], l = e.arrays[(r + 1) % we];
        if (!a || a.destroyed || !l) continue;
        i(r === 0 ? 0 : 1, Math.max(0, r - 1) >> 1), t.setVertexCount(s.pointsNumber), t.setBindings({
          positionsTexture: o.previousPositionTexture,
          exitTexture: o.exitTexture,
          // Pass 0 never samples previousSlot, but the binding must exist for the
          // draw to run; the other array is never pass 0's render target.
          previousSlot: l
        });
        const c = n.beginRenderPass({
          framebuffer: a,
          // Cleared slot = empty: index -1 with hash 1 keeps later passes ineligible
          clearColor: [-1, 1, 0, 0],
          clearDepth: 1
        });
        t.draw(c), c.end();
      }
  }
  /**
   * Allocates the octree level pyramid: 3D grids of 8³, 16³, … up to an adaptive
   * finest resolution (~2·∛n cells per axis, capped at MAX_LEVEL_GRID_SIZE_3D),
   * each flattened into a 2D texture of tiled z-slices. Below the brute-force
   * threshold the octree is not used, so no targets are kept.
   * Textures are not zero-filled here — drawLevels3D clears them every tick.
   */
  createLevels3D() {
    const { device: e } = this, t = this.data.pointsNumber ?? 0;
    if (t <= ut) {
      this.destroyLevelTargets3D(), this.levels3D = 0;
      return;
    }
    const i = pt(t);
    this.levels3D = Math.log2(i / xe) + 1;
    for (let s = 0; s < this.levels3D; s += 1) {
      const o = xe * Math.pow(2, s), r = Math.ceil(Math.sqrt(o)), a = o * r, l = o * Math.ceil(o / r), c = this.levelTargets3D.get(s);
      if (c && c.width === a && c.height === l) continue;
      c && (c.fbo.destroyed || c.fbo.destroy(), c.texture.destroyed || c.texture.destroy());
      const d = e.createTexture({
        width: a,
        height: l,
        format: "rgba32float",
        usage: S.SAMPLE | S.RENDER
      }), u = e.createFramebuffer({
        width: a,
        height: l,
        colorAttachments: [d]
      });
      this.levelTargets3D.set(s, { texture: d, fbo: u, gridSize: o, tilesPerRow: r, width: a, height: l });
    }
    for (const [s, o] of Array.from(this.levelTargets3D.entries()))
      s >= this.levels3D && (o.fbo.destroyed || o.fbo.destroy(), o.texture.destroyed || o.texture.destroy(), this.levelTargets3D.delete(s));
    const n = this.levelTargets3D.get(this.levels3D - 1);
    n && (this.nearField3D = this.createNearFieldSlots(this.nearField3D, n.width, n.height));
  }
  /**
   * Allocates the grid level pyramid: grids of 8², 16², … up to an adaptive
   * finest resolution (~2·√n cells per axis, floored at 8² and capped at
   * MAX_GRID_SIZE). Textures are not zero-filled here — drawLevels clears them
   * every tick.
   */
  createLevels() {
    const { device: e } = this, t = this.data.pointsNumber ?? 0, i = Xe(t);
    this.levels = Math.log2(i / xe) + 1;
    for (let s = 0; s < this.levels; s += 1) {
      if (this.levelTargets.has(s)) continue;
      const o = xe * Math.pow(2, s), r = e.createTexture({
        width: o,
        height: o,
        format: "rgba32float",
        usage: S.SAMPLE | S.RENDER
      }), a = e.createFramebuffer({
        width: o,
        height: o,
        colorAttachments: [r]
      });
      this.levelTargets.set(s, { texture: r, fbo: a, gridSize: o });
    }
    for (const [s, o] of Array.from(this.levelTargets.entries()))
      s >= this.levels && (o.fbo.destroyed || o.fbo.destroy(), o.texture.destroyed || o.texture.destroy(), this.levelTargets.delete(s));
    const n = this.levelTargets.get(this.levels - 1);
    n && (this.nearField = this.createNearFieldSlots(this.nearField, n.gridSize, n.gridSize));
  }
  /**
   * Allocates the near-field sampling resources over a finest level of the
   * given image size: the two slot array textures ([point index, hash] per
   * cell per layer), the depth attachment the peel's smallest-hash selection
   * needs, and one framebuffer per slot.
   *
   * These follow the finest level, and that level does change size as the graph
   * grows or shrinks (it snaps to powers of two) — and the slot count changes
   * with the configuration too. If what we already have matches, it is kept;
   * otherwise it is thrown away and rebuilt.
   */
  createNearFieldSlots(e, t, i) {
    const { device: n } = this, s = this.nearFieldSlotCount;
    if (e && e.width === t && e.height === i && e.count === s && e.fbos.length === s && e.fbos.every((c) => !c.destroyed) && e.arrays.every((c) => !c.destroyed) && !e.depth.destroyed) return e;
    e && this.destroyNearFieldSlots(e);
    const o = Math.ceil(s / we), r = [];
    for (let c = 0; c < we; c += 1)
      r.push(n.createTexture({
        dimension: "2d-array",
        width: t,
        height: i,
        depth: o,
        format: "rg32float",
        usage: S.SAMPLE | S.RENDER
      }));
    const a = n.createTexture({
      width: t,
      height: i,
      format: "depth24plus",
      usage: S.RENDER
    }), l = [];
    for (let c = 0; c < s; c += 1)
      l.push(n.createFramebuffer({
        width: t,
        height: i,
        colorAttachments: [r[c % we].createView({ dimension: "2d", baseArrayLayer: c >> 1, arrayLayerCount: 1, mipLevelCount: 1 })],
        depthStencilAttachment: a
      }));
    return { count: s, width: t, height: i, arrays: r, depth: a, fbos: l };
  }
  destroyNearFieldSlots(e) {
    for (const t of e.fbos)
      t.destroyed || t.destroy();
    for (const t of e.arrays)
      t.destroyed || t.destroy();
    e.depth.destroyed || e.depth.destroy();
  }
  destroyLevelTargets() {
    for (const e of this.levelTargets.values())
      e.fbo.destroyed || e.fbo.destroy(), e.texture.destroyed || e.texture.destroy();
    this.levelTargets.clear(), this.nearField && this.destroyNearFieldSlots(this.nearField), this.nearField = void 0;
  }
  destroyLevelTargets3D() {
    for (const e of this.levelTargets3D.values())
      e.fbo.destroyed || e.fbo.destroy(), e.texture.destroyed || e.texture.destroy();
    this.levelTargets3D.clear(), this.nearField3D && this.destroyNearFieldSlots(this.nearField3D), this.nearField3D = void 0;
  }
  drawLevels() {
    const { device: e, store: t, data: i, points: n } = this;
    if (n && !(!this.calculateLevelsCommand || !this.calculateLevelsUniformStore) && !(!n.previousPositionTexture || n.previousPositionTexture.destroyed) && !(!n.exitTexture || n.exitTexture.destroyed) && i.pointsNumber && this.pointIndices)
      for (let s = 0; s < this.levels; s += 1) {
        const o = this.levelTargets.get(s);
        if (!o || o.fbo.destroyed || o.texture.destroyed) continue;
        this.calculateLevelsUniformStore.setUniforms({
          calculateLevelsPreciseUniforms: {
            levelGridSize: o.gridSize,
            // Computed per level from the space size so the power-of-two halving
            // chain stays bit-exact between levels (the coverage invariant relies on it).
            cellSize: t.adjustedSpaceSize / o.gridSize
          }
        }), this.calculateLevelsCommand.setVertexCount(i.pointsNumber), this.calculateLevelsCommand.setBindings({
          positionsTexture: n.previousPositionTexture,
          exitTexture: n.exitTexture
        });
        const r = e.beginRenderPass({
          framebuffer: o.fbo,
          clearColor: [0, 0, 0, 0]
        });
        this.calculateLevelsCommand.draw(r), r.end();
      }
  }
  /**
   * One additive pass per grid level into the velocity FBO, then the near-field
   * pass reading the finest level to close its 3×3 neighborhood.
   */
  drawForces() {
    const { device: e, store: t, points: i } = this;
    if (!i || !this.forceLevelCommand || !this.forceLevelUniformStore || !this.forceNearFieldCommand || !this.forceNearFieldUniformStore) return;
    const n = this.nearField;
    if (!n || n.arrays.some((r) => r.destroyed) || !i.previousPositionTexture || i.previousPositionTexture.destroyed || !this.randomValuesTexture || this.randomValuesTexture.destroyed || !i.velocityFbo || i.velocityFbo.destroyed) return;
    const s = this.preciseFarField, o = e.beginRenderPass({
      framebuffer: i.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    for (let r = 0; r < this.levels; r += 1) {
      const a = this.levelTargets.get(r);
      if (!a || a.texture.destroyed) continue;
      const l = t.adjustedSpaceSize / a.gridSize;
      this.forceLevelUniformStore.setUniforms({
        forceLevelPreciseUniforms: {
          levelGridSize: a.gridSize,
          cellSize: l,
          isFirstLevel: r === 0 ? 1 : 0,
          shellRadius: ze(r, this.levels, s),
          parentShellRadius: r === 0 ? 0 : ze(r - 1, this.levels, s),
          alpha: t.alpha,
          repulsion: this.config.simulationRepulsion
        }
      }), this.forceLevelCommand.setBindings({
        positionsTexture: i.previousPositionTexture,
        levelTexture: a.texture
      }), this.forceLevelCommand.draw(o), r === this.levels - 1 && (this.forceNearFieldUniformStore.setUniforms({
        forceNearFieldUniforms: {
          pointsTextureSize: t.pointsTextureSize ?? 0,
          levelGridSize: a.gridSize,
          maxStep: ft(t.adjustedSpaceSize, this.data.pointsNumber ?? 0),
          alpha: t.alpha,
          repulsion: this.config.simulationRepulsion,
          slotCount: n.count
        }
      }), this.forceNearFieldCommand.setBindings({
        positionsTexture: i.previousPositionTexture,
        levelTexture: a.texture,
        randomValues: this.randomValuesTexture,
        slotsEven: n.arrays[0],
        slotsOdd: n.arrays[1]
      }), this.forceNearFieldCommand.draw(o));
    }
    o.end();
  }
}
const In = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec4 rgba;

out vec4 fragColor;

void main() {
  fragColor = rgba;
}`, Rn = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

uniform sampler2D positionsTexture;
uniform sampler2D clusterTexture;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform calculateCentermassUniforms {
  float clustersTextureSize;
} calculateCentermass;

#define clustersTextureSize calculateCentermass.clustersTextureSize
#else
uniform float clustersTextureSize;
#endif

in vec2 pointIndices;

out vec4 rgba;

void main() {
  rgba = vec4(0.0);

  ivec2 pointTexel = ivec2(pointIndices);

  // Absent points must not contribute to their cluster's centroid. (exit.G = absent)
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  // Payload accumulated per cluster pixel: [sum(x), sum(y), count, sum(z)].
  // The position texture stores z in the alpha channel in 3D mode.
#ifdef SPACE_3D
  rgba = vec4(pointPosition.xy, 1.0, pointPosition.a);
#else
  rgba = vec4(pointPosition.xy, 1.0, 0.0);
#endif

  vec4 pointClusterIndices = texelFetch(clusterTexture, pointTexel, 0);
  // Unclustered points ([-1, -1]) must not contribute mass to any cluster —
  // vec2(0.0) is the NDC center (a real cluster's texel), so cull them off-screen.
  if (pointClusterIndices.x < 0.0 || pointClusterIndices.y < 0.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 1.0;
    return;
  }
  vec2 xy = 2.0 * (pointClusterIndices.xy + 0.5) / clustersTextureSize - 1.0;

  gl_Position = vec4(xy, 0.0, 1.0);
  gl_PointSize = 1.0;
}
`, An = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

uniform sampler2D positionsTexture;
uniform sampler2D centermassTexture;
uniform sampler2D clusterTexture;
uniform sampler2D clusterPositionsTexture;
uniform sampler2D clusterForceCoefficient;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform applyForcesUniforms {
  float alpha;
  float clusterCoefficient;
} applyForces;

#define alpha applyForces.alpha
#define clusterCoefficient applyForces.clusterCoefficient
#else
uniform float alpha;
uniform float clusterCoefficient;
#endif

out vec4 fragColor;


void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec4 velocity = vec4(0.0);
  vec4 pointClusterIndices = texelFetch(clusterTexture, pointTexel, 0);
  // no cluster, so no forces
  if (pointClusterIndices.x >= 0.0 && pointClusterIndices.y >= 0.0) {
    // clusterTexture stores whole texel coordinates, so truncating to int is exact.
    ivec2 clusterTexel = ivec2(pointClusterIndices.xy);
#ifdef SPACE_3D
    // positioning points to custom cluster position or either to the center of mass;
    // the centermass texture holds [sum(x), sum(y), count, sum(z)] and the position
    // texture stores z in the alpha channel
    vec4 custom = texelFetch(clusterPositionsTexture, clusterTexel, 0);
    vec4 centermassValues = texelFetch(centermassTexture, clusterTexel, 0);
    vec3 centermass = vec3(centermassValues.rg, centermassValues.a) / centermassValues.b;
    vec3 clusterPositions;
    if (custom.a < 1.0) {
      clusterPositions = centermass;
    } else {
      // A 2D target leaves z at the cluster centroid.
      clusterPositions = vec3(custom.xy, custom.a > 2.5 ? custom.b : centermass.z);
    }
    vec4 clusterCustomCoeff = texelFetch(clusterForceCoefficient, pointTexel, 0);
    vec3 distVector = clusterPositions - vec3(pointPosition.xy, pointPosition.a);
    float dist = length(distVector);
    if (dist > 0.0) {
      float addV = alpha * dist * clusterCoefficient * clusterCustomCoeff.r;
      // z velocity lives in the blue channel (update-position.frag SPACE_3D contract)
      velocity.rgb += addV * normalize(distVector);
    }
#else
    // positioning points to custom cluster position or either to the center of mass
    vec4 custom = texelFetch(clusterPositionsTexture, clusterTexel, 0);
    vec2 clusterPositions = custom.xy;
    if (custom.a < 1.0) {
      vec4 centermassValues = texelFetch(centermassTexture, clusterTexel, 0);
      clusterPositions = centermassValues.xy / centermassValues.b;
    }
    vec4 clusterCustomCoeff = texelFetch(clusterForceCoefficient, pointTexel, 0);
    vec2 distVector = clusterPositions.xy - pointPosition.xy;
    float dist = length(distVector);
    if (dist > 0.0) {
      float addV = alpha * dist * clusterCoefficient * clusterCustomCoeff.r;
      velocity.rg += addV * normalize(distVector);
    }
#endif
  }

  fragColor = velocity;
}`;
class Ln extends Y {
  constructor() {
    super(...arguments), this.programsSpaceDimensions = 2, this.cachedCentroidPositions = null, this.isCentroidReadbackWanted = !1, this.lastCentroidReadStep = -1;
  }
  /** Whether a non-blocking centroid readback is still awaiting the GPU. */
  get hasPendingCentroidReadback() {
    var e;
    return ((e = this.centroidReadback) == null ? void 0 : e.inFlight) ?? !1;
  }
  /** Whether a non-blocking read is waiting on a readback that no frame has issued yet. */
  get needsCentroidReadback() {
    var e;
    return this.isCentroidReadbackWanted && ((e = this.points) == null ? void 0 : e.areClusterCentroidsUpToDate) === !1;
  }
  /** Whether the GPU has yet to reach the centroid copy in flight. */
  get isCentroidReadbackPending() {
    var e;
    return ((e = this.centroidReadback) == null ? void 0 : e.isPending) ?? !1;
  }
  create() {
    var d, u, f;
    this.cachedCentroidPositions = null, (d = this.centroidReadback) == null || d.destroy(), this.centroidReadback = void 0;
    const { device: e, store: t, data: i } = this, { pointsTextureSize: n } = t;
    if (i.pointsNumber === void 0 || !i.pointClusters && !i.clusterPositions) return;
    this.clusterCount = (i.pointClusters ?? []).reduce((p, m) => m === void 0 || m < 0 ? p : Math.max(p, m), 0) + 1, this.clustersTextureSize = Math.ceil(Math.sqrt(this.clusterCount));
    const s = this.previousPointsTextureSize !== n || this.previousClustersTextureSize !== this.clustersTextureSize || this.previousClusterCount !== this.clusterCount, o = n * n * 4, r = this.clustersTextureSize * this.clustersTextureSize * 4, a = new Float32Array(o), l = new Float32Array(r), c = new Float32Array(o).fill(1);
    if (i.clusterPositions) {
      const p = i.clusterPositionsDimensions;
      for (let m = 0; m < this.clusterCount; ++m) {
        const g = i.clusterPositions[m * p], v = i.clusterPositions[m * p + 1], x = p === 3 ? i.clusterPositions[m * p + 2] : 0;
        !Number.isFinite(g) || !Number.isFinite(v) || !Number.isFinite(x) || (l[m * 4] = g, l[m * 4 + 1] = v, l[m * 4 + 2] = x, l[m * 4 + 3] = p);
      }
    }
    for (let p = 0; p < i.pointsNumber; ++p) {
      const m = (u = i.pointClusters) == null ? void 0 : u[p];
      m === void 0 ? (a[p * 4 + 0] = -1, a[p * 4 + 1] = -1) : (a[p * 4 + 0] = m % this.clustersTextureSize, a[p * 4 + 1] = Math.floor(m / this.clustersTextureSize)), i.clusterStrength && (c[p * 4 + 0] = i.clusterStrength[p] ?? 1);
    }
    if (!this.clusterTexture || s ? (this.clusterTexture && !this.clusterTexture.destroyed && this.clusterTexture.destroy(), this.clusterTexture = e.createTexture({
      width: n,
      height: n,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER | S.COPY_DST
    }), this.clusterTexture.copyImageData({
      data: a,
      bytesPerRow: C("rgba32float", n),
      mipLevel: 0,
      x: 0,
      y: 0
    })) : this.clusterTexture.copyImageData({
      data: a,
      bytesPerRow: C("rgba32float", n),
      mipLevel: 0,
      x: 0,
      y: 0
    }), !this.clusterPositionsTexture || s ? (this.clusterPositionsTexture && !this.clusterPositionsTexture.destroyed && this.clusterPositionsTexture.destroy(), this.clusterPositionsTexture = e.createTexture({
      width: this.clustersTextureSize,
      height: this.clustersTextureSize,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER | S.COPY_DST
    }), this.clusterPositionsTexture.copyImageData({
      data: l,
      bytesPerRow: C("rgba32float", this.clustersTextureSize),
      mipLevel: 0,
      x: 0,
      y: 0
    })) : this.clusterPositionsTexture.copyImageData({
      data: l,
      bytesPerRow: C("rgba32float", this.clustersTextureSize),
      mipLevel: 0,
      x: 0,
      y: 0
    }), !this.clusterForceCoefficientTexture || s ? (this.clusterForceCoefficientTexture && !this.clusterForceCoefficientTexture.destroyed && this.clusterForceCoefficientTexture.destroy(), this.clusterForceCoefficientTexture = e.createTexture({
      width: n,
      height: n,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER | S.COPY_DST
    }), this.clusterForceCoefficientTexture.copyImageData({
      data: c,
      bytesPerRow: C("rgba32float", n),
      mipLevel: 0,
      x: 0,
      y: 0
    })) : this.clusterForceCoefficientTexture.copyImageData({
      data: c,
      bytesPerRow: C("rgba32float", n),
      mipLevel: 0,
      x: 0,
      y: 0
    }), !this.centermassTexture || this.previousClustersTextureSize !== this.clustersTextureSize ? (this.centermassFbo && !this.centermassFbo.destroyed && this.centermassFbo.destroy(), this.centermassTexture && !this.centermassTexture.destroyed && this.centermassTexture.destroy(), this.centermassTexture = e.createTexture({
      width: this.clustersTextureSize,
      height: this.clustersTextureSize,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER | S.COPY_DST
    }), this.centermassTexture.copyImageData({
      data: new Float32Array(r).fill(0),
      bytesPerRow: C("rgba32float", this.clustersTextureSize),
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.centermassFbo = e.createFramebuffer({
      width: this.clustersTextureSize,
      height: this.clustersTextureSize,
      colorAttachments: [this.centermassTexture]
    })) : this.centermassTexture.copyImageData({
      data: new Float32Array(r).fill(0),
      bytesPerRow: C("rgba32float", this.clustersTextureSize),
      mipLevel: 0,
      x: 0,
      y: 0
    }), !this.pointIndices || this.previousPointsTextureSize !== n) {
      this.pointIndices && !this.pointIndices.destroyed && this.pointIndices.destroy();
      const p = be(t.pointsTextureSize);
      this.pointIndices = e.createBuffer({
        data: p,
        usage: P.VERTEX | P.COPY_DST
      }), (f = this.calculateCentermassCommand) == null || f.setAttributes({
        pointIndices: this.pointIndices
      });
    }
    this.previousPointsTextureSize = n, this.previousClustersTextureSize = this.clustersTextureSize, this.previousClusterCount = this.clusterCount;
  }
  initPrograms() {
    var n, s;
    const { device: e, store: t, data: i } = this;
    i.pointsNumber === void 0 || !i.pointClusters && !i.clusterPositions || (this.programsSpaceDimensions !== t.spaceDimensions && (this.programsSpaceDimensions = t.spaceDimensions, (n = this.calculateCentermassCommand) == null || n.destroy(), this.calculateCentermassCommand = void 0, (s = this.applyForcesCommand) == null || s.destroy(), this.applyForcesCommand = void 0), this.calculateCentermassUniformStore || (this.calculateCentermassUniformStore = new z(e, {
      calculateCentermassUniforms: {
        uniformTypes: {
          clustersTextureSize: "f32"
        },
        defaultUniforms: {
          clustersTextureSize: this.clustersTextureSize ?? 0
        }
      }
    })), this.calculateCentermassCommand || (this.calculateCentermassCommand = new D(e, {
      fs: In,
      vs: Rn,
      topology: "point-list",
      vertexCount: i.pointsNumber ?? 0,
      attributes: {
        ...this.pointIndices && { pointIndices: this.pointIndices }
      },
      bufferLayout: [
        { name: "pointIndices", format: "float32x2" }
        // 2 floats per vertex
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        // Enable uniform buffers
        ...t.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        calculateCentermassUniforms: this.calculateCentermassUniformStore.getManagedUniformBuffer("calculateCentermassUniforms")
        // All texture bindings will be set dynamically in calculateCentermass() method
      },
      parameters: {
        ...T,
        blend: !0,
        blendColorOperation: "add",
        blendColorSrcFactor: "one",
        blendColorDstFactor: "one",
        blendAlphaOperation: "add",
        blendAlphaSrcFactor: "one",
        blendAlphaDstFactor: "one",
        depthWriteEnabled: !1,
        depthCompare: "always"
      }
    })), this.applyForcesUniformStore || (this.applyForcesUniformStore = new z(e, {
      applyForcesUniforms: {
        uniformTypes: {
          alpha: "f32",
          clusterCoefficient: "f32"
        },
        defaultUniforms: {
          alpha: t.alpha,
          clusterCoefficient: this.config.simulationCluster
        }
      }
    })), this.applyForcesVertexCoordBuffer || (this.applyForcesVertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.applyForcesCommand || (this.applyForcesCommand = new D(e, {
      fs: An,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.applyForcesVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
        // 2 floats per vertex
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        // Enable uniform buffers
        ...t.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        applyForcesUniforms: this.applyForcesUniformStore.getManagedUniformBuffer("applyForcesUniforms")
        // All texture bindings will be set dynamically in run() method
      },
      parameters: T
    })));
  }
  /**
   * Sums each cluster's point positions into `centermassFbo` (x, y, count, z per texel).
   * @param positionsTexture The positions to sum: `previousPositionTexture` inside a simulation
   * step, where the swap has just made it the freshest; `currentPositionTexture` anywhere else.
   * @returns Whether the pass ran; it is skipped while GPU resources are missing.
   */
  calculateCentermass(e) {
    const { device: t, points: i } = this;
    if (!i || !this.calculateCentermassCommand || !this.calculateCentermassUniformStore || !this.pointIndices || !this.centermassFbo || this.centermassFbo.destroyed || !this.clusterTexture || this.clusterTexture.destroyed || !e || e.destroyed || !i.exitTexture || i.exitTexture.destroyed) return !1;
    this.calculateCentermassCommand.setVertexCount(this.data.pointsNumber ?? 0), this.calculateCentermassUniformStore.setUniforms({
      calculateCentermassUniforms: {
        clustersTextureSize: this.clustersTextureSize ?? 0
      }
    }), this.calculateCentermassCommand.setBindings({
      clusterTexture: this.clusterTexture,
      positionsTexture: e,
      exitTexture: i.exitTexture
    });
    const n = t.beginRenderPass({
      framebuffer: this.centermassFbo,
      clearColor: [0, 0, 0, 0]
    });
    return this.calculateCentermassCommand.draw(n), n.end(), !0;
  }
  /**
   * Returns a cached result until the positions change, to avoid repeating the render
   * pass and the GPU-to-CPU transfer (`readPixels`), which stalls until the GPU catches up.
   *
   * With `nonBlocking`, changed positions don't stall: the result is the latest one
   * `resolveCentroidReadback()` has collected, a frame or more behind the drawn points.
   * It blocks only when there is no earlier result to return, or none with this stride.
   *
   * Do not mutate the returned array; it may be the internal cache.
   */
  getCentroidPositions(e = 2, t = !1) {
    var r, a, l, c, d;
    const i = ((r = this.points) == null ? void 0 : r.stepVersion) ?? 0, n = i - this.lastCentroidReadStep > Ft;
    this.lastCentroidReadStep = i;
    const s = ((a = this.cachedCentroidPositions) == null ? void 0 : a.dimensions) === e ? this.cachedCentroidPositions.positions : void 0;
    if ((l = this.points) != null && l.areClusterCentroidsUpToDate && s && !this.hasPendingCentroidReadback) return s;
    if (t && s && !n)
      return this.centroidReadbackDimensions = e, this.isCentroidReadbackWanted = !0, s;
    if (this.isCentroidReadbackWanted = !1, (c = this.centroidReadback) == null || c.cancel(), this.calculateCentermass((d = this.points) == null ? void 0 : d.currentPositionTexture), !this.centermassFbo || this.centermassFbo.destroyed || this.clusterCount === void 0) return [];
    const o = this.cacheCentroidPositions(N(this.device, this.centermassFbo), e);
    return this.points && (this.points.areClusterCentroidsUpToDate = !0), o;
  }
  /**
   * Sums the frame's final positions and starts a non-blocking read of them for
   * `resolveCentroidReadback()` to collect on a later frame. Does nothing unless a non-blocking
   * read asked for one and positions changed since the last issue, so it can run at the end of
   * every frame.
   */
  requestCentroidReadback() {
    var s, o, r;
    if (!this.isCentroidReadbackWanted || ((s = this.points) == null ? void 0 : s.areClusterCentroidsUpToDate) !== !1 || (o = this.centroidReadback) != null && o.inFlight || !this.centermassFbo || this.centermassFbo.destroyed || this.clusterCount === void 0) return;
    const e = this.device.gl, t = this.centermassFbo.handle;
    if (!e || !t || !this.calculateCentermass((r = this.points) == null ? void 0 : r.currentPositionTexture)) return;
    const { width: i, height: n } = this.centermassFbo;
    this.centroidReadback || (this.centroidReadback = new ae(e, i * n * 4)), this.centroidReadback.issue(t, 0, 0, i, n) && (this.isCentroidReadbackWanted = !1, this.points && (this.points.areClusterCentroidsUpToDate = !0));
  }
  /** Caches the positions of a finished `requestCentroidReadback()`, if one has finished. */
  resolveCentroidReadback() {
    var t;
    if (!((t = this.centroidReadback) != null && t.inFlight)) return;
    const e = this.centroidReadback.poll();
    e ? this.cacheCentroidPositions(e, this.centroidReadbackDimensions ?? 2) : !this.centroidReadback.inFlight && this.points && (this.points.areClusterCentroidsUpToDate = !1);
  }
  /** Drops the centroid copy in flight; the next read recomputes or asks again. */
  cancelCentroidReadback() {
    var e;
    (e = this.centroidReadback) != null && e.inFlight && (this.centroidReadback.cancel(), this.points && (this.points.areClusterCentroidsUpToDate = !1));
  }
  run() {
    var t, i;
    if (!this.data.pointClusters && !this.data.clusterPositions || (this.calculateCentermass((t = this.points) == null ? void 0 : t.previousPositionTexture), !this.applyForcesCommand || !this.applyForcesUniformStore) || !this.clusterTexture || this.clusterTexture.destroyed || !this.centermassTexture || this.centermassTexture.destroyed || !this.clusterPositionsTexture || this.clusterPositionsTexture.destroyed || !this.clusterForceCoefficientTexture || this.clusterForceCoefficientTexture.destroyed || !((i = this.points) != null && i.previousPositionTexture) || this.points.previousPositionTexture.destroyed || !this.points.velocityFbo || this.points.velocityFbo.destroyed) return;
    this.applyForcesUniformStore.setUniforms({
      applyForcesUniforms: {
        alpha: this.store.alpha,
        clusterCoefficient: this.config.simulationCluster
      }
    }), this.applyForcesCommand.setBindings({
      clusterTexture: this.clusterTexture,
      centermassTexture: this.centermassTexture,
      clusterPositionsTexture: this.clusterPositionsTexture,
      clusterForceCoefficient: this.clusterForceCoefficientTexture,
      positionsTexture: this.points.previousPositionTexture
    });
    const e = this.device.beginRenderPass({
      framebuffer: this.points.velocityFbo,
      clearColor: [0, 0, 0, 0]
    });
    this.applyForcesCommand.draw(e), e.end();
  }
  /**
   * Destruction order matters
   * Models -> Framebuffers -> Textures -> UniformStores -> Buffers
   */
  destroy() {
    var e, t, i, n, s;
    this.cachedCentroidPositions = null, (e = this.centroidReadback) == null || e.destroy(), this.centroidReadback = void 0, (t = this.calculateCentermassCommand) == null || t.destroy(), this.calculateCentermassCommand = void 0, (i = this.applyForcesCommand) == null || i.destroy(), this.applyForcesCommand = void 0, this.centermassFbo && !this.centermassFbo.destroyed && this.centermassFbo.destroy(), this.centermassFbo = void 0, this.clusterTexture && !this.clusterTexture.destroyed && this.clusterTexture.destroy(), this.clusterTexture = void 0, this.clusterPositionsTexture && !this.clusterPositionsTexture.destroyed && this.clusterPositionsTexture.destroy(), this.clusterPositionsTexture = void 0, this.clusterForceCoefficientTexture && !this.clusterForceCoefficientTexture.destroyed && this.clusterForceCoefficientTexture.destroy(), this.clusterForceCoefficientTexture = void 0, this.centermassTexture && !this.centermassTexture.destroyed && this.centermassTexture.destroy(), this.centermassTexture = void 0, (n = this.calculateCentermassUniformStore) == null || n.destroy(), this.calculateCentermassUniformStore = void 0, (s = this.applyForcesUniformStore) == null || s.destroy(), this.applyForcesUniformStore = void 0, this.pointIndices && !this.pointIndices.destroyed && this.pointIndices.destroy(), this.pointIndices = void 0, this.applyForcesVertexCoordBuffer && !this.applyForcesVertexCoordBuffer.destroyed && this.applyForcesVertexCoordBuffer.destroy(), this.applyForcesVertexCoordBuffer = void 0;
  }
  /**
   * Builds the centroid array from a centermass readback ([sum(x), sum(y), count, sum(z)]
   * per cluster) with the requested stride, and stores it as the cache.
   */
  cacheCentroidPositions(e, t) {
    const i = this.clusterCount ?? 0, n = [];
    n.length = i * t;
    for (let s = 0; s < i; s += 1) {
      const o = e[s * 4 + 0], r = e[s * 4 + 1], a = e[s * 4 + 2], l = e[s * 4 + 3];
      o !== void 0 && r !== void 0 && a !== void 0 && (n[s * t] = o / a, n[s * t + 1] = r / a, t === 3 && (n[s * t + 2] = (l ?? 0) / a));
    }
    return this.cachedCentroidPositions = { dimensions: t, positions: n }, n;
  }
}
const mt = (
  /* glsl */
  `
const float SQUARE_HALF_SIZE = 0.8;
const float TRIANGLE_HALF_EDGE = 0.9;
const float DIAMOND_HALF_WIDTH = 0.8;
const float DIAMOND_ASPECT = 1.2;
const float PENTAGON_APOTHEM = 0.726542528;
const float HEXAGON_APOTHEM = 0.8;
const float STAR_OUTER_RADIUS = 0.9;
const float STAR_INNER_RATIO = 0.45;
const float CROSS_HALF_LENGTH = 0.8;
const float CROSS_HALF_THICKNESS = 0.3;

const float STROKE_MAX_DEPTH = 0.5;

float shapeInradius(float shape) {
  if (shape == 1.0) return SQUARE_HALF_SIZE;
  else if (shape == 2.0) return TRIANGLE_HALF_EDGE / sqrt(3.0);
  else if (shape == 3.0) return DIAMOND_HALF_WIDTH * DIAMOND_ASPECT / sqrt(DIAMOND_ASPECT * DIAMOND_ASPECT + 1.0);
  else if (shape == 4.0) return PENTAGON_APOTHEM;
  else if (shape == 5.0) return HEXAGON_APOTHEM;
  else if (shape == 6.0) return STAR_OUTER_RADIUS * STAR_INNER_RATIO;
  else if (shape == 7.0) return CROSS_HALF_THICKNESS;
  else return 1.0;
}
`
), gt = {
  name: "shapeGeometry",
  vs: mt,
  fs: mt
}, vt = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

uniform sampler2D imageAtlasTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform drawFragmentUniforms {
  float greyoutOpacity;
  float pointOpacity;
  float isDarkenGreyout;
  vec4 backgroundColor;
  float outlineWidth;
  float renderMode;
  float pickingAlpha;
  float pickingIndexOffset;
  float sphereShading;
} drawFragment;

#define greyoutOpacity drawFragment.greyoutOpacity
#define pointOpacity drawFragment.pointOpacity
#define isDarkenGreyout drawFragment.isDarkenGreyout
#define backgroundColor drawFragment.backgroundColor
#define outlineWidth drawFragment.outlineWidth
#define renderMode drawFragment.renderMode
#define pickingAlpha drawFragment.pickingAlpha
#define pickingIndexOffset drawFragment.pickingIndexOffset
#define sphereShading drawFragment.sphereShading
#else
uniform float greyoutOpacity;
uniform float pointOpacity;
uniform float isDarkenGreyout;
uniform vec4 backgroundColor;
uniform float outlineWidth;
uniform float renderMode;
uniform float pickingAlpha;
uniform float pickingIndexOffset;
uniform float sphereShading;
#endif


in vec4 resolvedRingColor;
in float pointShape;
in float isGreyedOut;
in float isOutlined;
in vec4 shapeColor;
in vec4 imageAtlasUV;
in float shapeSize;
in float imageSizeVarying;
in float overallSize;
flat in float vPointIndex;
in float depthFadeVarying;
#ifdef USE_POINT_STROKES
in vec4 strokeColor;
in float strokeWidthPx;
#endif

out vec4 fragColor;

// Occlusion culling splits fragments between the opaque core pass (renderMode 1)
// and the blended fringe pass (renderMode 2) at this final-alpha threshold
const float OPAQUE_ALPHA_THRESHOLD = 0.999;

// Shape constants
const float CIRCLE = 0.0;
const float SQUARE = 1.0;
const float TRIANGLE = 2.0;
const float DIAMOND = 3.0;
const float PENTAGON = 4.0;
const float HEXAGON = 5.0;
const float STAR = 6.0;
const float CROSS = 7.0;
const float NONE = 8.0;

// Distance functions for different shapes
float circleDistance(vec2 p) {
    return dot(p, p);
}

// Function to apply greyout logic to image colors
vec4 applyGreyoutToImage(vec4 imageColor, float isGreyedOutValue) {
    vec3 finalColor = imageColor.rgb;
    float finalAlpha = imageColor.a;
    
    if (isGreyedOutValue > 0.0) {
        float blendFactor = 0.65; // Controls how much to modify (0.0 = original, 1.0 = target color)
        
        if (isDarkenGreyout > 0.0) {
            finalColor = mix(finalColor, vec3(0.2), blendFactor);
        } else {
            finalColor = mix(finalColor, max(backgroundColor.rgb, vec3(0.8)), blendFactor);
        }
    }
    
    return vec4(finalColor, finalAlpha);
}

float squareDistance(vec2 p) {
    vec2 d = abs(p) - vec2(SQUARE_HALF_SIZE);
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

float triangleDistance(vec2 p) {
    const float k = sqrt(3.0);   // ≈1.732; slope of 60° lines for an equilateral triangle
    const float r = TRIANGLE_HALF_EDGE; // half the edge length; each edge is 2r
    p.x = abs(p.x) - r;          // fold the X axis and shift: the base corner is at the origin
    p.y += 0.55;                 // move the base (y = -0.55 in the core) to y = 0. The centred offset is
                                 // r/k = 0.52; 0.55 keeps the apex at 1.01 rather than 1.04

    // Reflect across the corner's bisector: the slanted edge maps onto the x axis,
    // corner at x = 0, apex at x = -2r
    if (p.x + k * p.y > 0.0)
        p = vec2(p.x - k * p.y,  -k * p.x - p.y) / 2.0;

    // Distance to the edge as the segment [-2r, 0] on the x axis
    p.x -= clamp(p.x, -2.0 * r, 0.0);

    // Return signed distance: negative = inside; positive = outside
    return -length(p) * sign(p.y);
}

float diamondDistance(vec2 p) {
    // Rhombus signed-distance (Inigo Quilez): b holds the half-diagonals
    const vec2 b = vec2(DIAMOND_HALF_WIDTH, DIAMOND_HALF_WIDTH * DIAMOND_ASPECT);
    p = abs(p);
    float h = clamp(((b.x - 2.0 * p.x) * b.x - (b.y - 2.0 * p.y) * b.y) / dot(b, b), -1.0, 1.0);
    float d = length(p - 0.5 * b * vec2(1.0 - h, 1.0 + h));
    return d * sign(p.x * b.y + p.y * b.x - b.x * b.y);
}

float pentagonDistance(vec2 p) {
    // Regular pentagon signed-distance (Inigo Quilez)
    const vec3 k = vec3(0.809016994, 0.587785252, 0.726542528); // cos 36°, sin 36°, tan 36°
    const float r = PENTAGON_APOTHEM;                           // the flat edge is at y = r; equal to k.z by
                                                                // coincidence of the chosen size, not by construction
    p.x = abs(p.x);

    // Reflect across the two tilted edges ─ only if point is outside
    p -= 2.0 * min(dot(vec2(-k.x, k.y), p), 0.0) * vec2(-k.x, k.y);
    p -= 2.0 * min(dot(vec2( k.x, k.y), p), 0.0) * vec2( k.x, k.y);

    // distance to the flat edge as a segment: every corner folds onto x = ±r·tan 36°
    p -= vec2(clamp(p.x, -r * k.z, r * k.z), r);

    // Return signed distance (negative → inside, positive → outside)
    return length(p) * sign(p.y);
}

float hexagonDistance(vec2 p) {
    const vec3 k = vec3(-0.866025404, 0.5, 0.577350269);
    p = abs(p);
    p -= 2.0 * min(dot(k.xy, p), 0.0) * k.xy;
    p -= vec2(clamp(p.x, -k.z * HEXAGON_APOTHEM, k.z * HEXAGON_APOTHEM), HEXAGON_APOTHEM);
    return length(p) * sign(p.y);
}

float starDistance(vec2 p) {
    // 5-point star signed-distance function (adapted from Inigo Quilez)
    // r  – outer radius, rf – inner/outer radius ratio
    const float r  = STAR_OUTER_RADIUS;
    const float rf = STAR_INNER_RATIO;

    // Pre-computed rotation vectors for the star arms (36° increments)
    const vec2 k1 = vec2(0.809016994, -0.587785252);
    const vec2 k2 = vec2(-k1.x, k1.y);

    // Fold the plane into a single arm sector
    p.x = abs(p.x);
    p -= 2.0 * max(dot(k1, p), 0.0) * k1;
    p -= 2.0 * max(dot(k2, p), 0.0) * k2;
    p.x = abs(p.x);

    // Translate so the top tip of the star lies on the X-axis
    p.y -= r;

    // Vector describing the edge between an outer tip and its adjacent inner point
    vec2 ba = rf * vec2(-k1.y, k1.x) - vec2(0.0, 1.0);
    // Project the point onto that edge and clamp the projection to the segment
    float h = clamp(dot(p, ba) / dot(ba, ba), 0.0, r);

    // Return signed distance (negative => inside, positive => outside)
    return length(p - ba * h) * sign(p.y * ba.x - p.x * ba.y);
}

float crossDistance(vec2 p) {
    // Signed distance function for a cross (union of two rectangles)
    // Adapted from Inigo Quilez (https://iquilezles.org/)
    // Each arm has half-sizes CROSS_HALF_THICKNESS and CROSS_HALF_LENGTH
    p = abs(p);
    if (p.y > p.x) p = p.yx;       // exploit symmetry

    vec2 q = p - vec2(CROSS_HALF_LENGTH, CROSS_HALF_THICKNESS); // subtract half-sizes (length, thickness)

    // Standard rectangle SDF, then take union of the two arms
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0);
}

float getShapeDistance(vec2 p, float shape) {
    if (shape == SQUARE) return squareDistance(p);
    else if (shape == TRIANGLE) return triangleDistance(p);
    else if (shape == DIAMOND) return diamondDistance(p);
    else if (shape == PENTAGON) return pentagonDistance(p);
    else if (shape == HEXAGON) return hexagonDistance(p);
    else if (shape == STAR) return starDistance(p);
    else if (shape == CROSS) return crossDistance(p);
    else return circleDistance(p); // Default to circle
}

void main() {
    // Discard the fragment if the point is fully transparent and has no image
    if (shapeColor.a == 0.0 && imageAtlasUV.x == -1.0) {
        discard;
    }

    // Discard the fragment if the point has no shape and no image
    if (pointShape == NONE && imageAtlasUV.x == -1.0) {
        discard;
    }

    // Calculate coordinates within the point
    vec2 pointCoord = 2.0 * gl_PointCoord - 1.0;

    // pointCoord covers the full sprite, which is larger than the shape when the point is
    // outlined, carries a bigger image, or is under a pixel. Rescale it so the shape keeps
    // its intended size.
    vec2 shapeCoord = pointCoord;
    float shapeDiameterPx = overallSize;
    if (overallSize > shapeSize && shapeSize > 0.0) {
        shapeCoord = pointCoord * (overallSize / shapeSize);
        shapeDiameterPx = shapeSize;
    }

    vec4 finalShapeColor = vec4(0.0);
    vec4 finalImageColor = vec4(0.0);
    float shapeCoverage = 0.0;
    bool imageCovered = false;
    // Geometric sprite coverage (shape SDF / image / outline ring alpha, before any
    // color-alpha or opacity multiplies) — drives the 3D depth-write discard below.
    float coverage = 0.0;
    
    // Ramp of EDGE_RAMP_PX device pixels centred on the shape edge. The sprite is the shape's own
    // size: the outer half of the ramp is clipped only where the shape touches the sprite's sides.
    // A shape under one device pixel is drawn as a one-pixel core with alpha shape² / core², the
    // ink of its true area; a size of 0 has no shape.
    if (pointShape != NONE && shapeSize > 0.0) {
        float coreDiameterPx = max(shapeDiameterPx, 1.0);
        float smallAlpha = min(1.0, (shapeDiameterPx * shapeDiameterPx) / (coreDiameterPx * coreDiameterPx));
        vec2 coreCoord = shapeCoord * (shapeDiameterPx / coreDiameterPx); // -1..1 across the core
        float halfRampPx = EDGE_RAMP_PX * 0.5;

        // Signed distance to the edge in device pixels (negative inside). The fill ramp and the
        // stroke band below are both read off it, so they anti-alias identically.
        float edgeDistancePx;
        if (pointShape == CIRCLE) {
            // Along the radius: a ramp in r² skews coverage outward on small discs.
            float rPx = length(coreCoord) * coreDiameterPx * 0.5;
            edgeDistancePx = rPx - coreDiameterPx * 0.5;
        } else {
            edgeDistancePx = getShapeDistance(coreCoord, pointShape) * coreDiameterPx * 0.5;
        }
        float opacity = 1.0 - smoothstep(-halfRampPx, halfRampPx, edgeDistancePx);
        coverage = opacity;
        // Both uniform across the sprite; the 3D depth discard tests coverage alone.
        shapeCoverage = opacity;
        opacity *= smallAlpha * shapeColor.a;

        vec3 shapeRgb = shapeColor.rgb;
        #ifdef USE_POINT_STROKES
        // Edge stroke: an inset band [-strokeWidthPx, 0] along the edge in the per-point stroke
        // color (resolved in the vertex stage: explicit, or a lightness step from the fill).
        // Inset, so the point never grows and the sprite needs no room for it.
        if (strokeWidthPx > 0.0) {
            float bandDistancePx = abs(edgeDistancePx + strokeWidthPx * 0.5) - strokeWidthPx * 0.5;
            float stroke = 1.0 - smoothstep(-halfRampPx, halfRampPx, bandDistancePx);
            shapeRgb = mix(shapeRgb, strokeColor.rgb, stroke * strokeColor.a);
        }
        #endif

        finalShapeColor = vec4(shapeRgb, opacity);
    }

    // Handle image rendering with centering logic
    if (imageAtlasUV.x != -1.0) {
        // Calculate image coordinates with centering
        vec2 imageCoord = pointCoord;
        if (overallSize > imageSizeVarying && imageSizeVarying > 0.0) {
            // Image is smaller than overall size, center it
            float scale = imageSizeVarying / overallSize;
            imageCoord = pointCoord / scale;
            
            // Check if we're outside the valid image area
            if (abs(imageCoord.x) > 1.0 || abs(imageCoord.y) > 1.0) {
                // We're outside the image bounds, don't render the image
                finalImageColor = vec4(0.0);
            } else {
                // Sample from texture atlas
                vec2 atlasUV = mix(imageAtlasUV.xy, imageAtlasUV.zw, (imageCoord + 1.0) * 0.5);
                vec4 imageColor = texture(imageAtlasTexture, atlasUV);
                finalImageColor = applyGreyoutToImage(imageColor, isGreyedOut);
                imageCovered = imageColor.a > 0.0;
            }
        } else {
            // Image is same size or larger than overall size, no scaling needed
            // Sample from texture atlas
            vec2 atlasUV = mix(imageAtlasUV.xy, imageAtlasUV.zw, (imageCoord + 1.0) * 0.5);
            vec4 imageColor = texture(imageAtlasTexture, atlasUV);
            finalImageColor = applyGreyoutToImage(imageColor, isGreyedOut);
                imageCovered = imageColor.a > 0.0;
        }
    }

    coverage = max(coverage, finalImageColor.a);

    if (renderMode > 2.5) {
        if (!((shapeCoverage >= 0.5 && shapeColor.a > 0.0) || imageCovered)) discard;
        fragColor = vec4(encodePickingColor(vPointIndex + pickingIndexOffset), pickingAlpha);
        return;
    }

    float finalPointAlpha = max(finalShapeColor.a, finalImageColor.a);
    if (isGreyedOut > 0.0 && greyoutOpacity != -1.0) {
        finalPointAlpha *= greyoutOpacity;
    } else {
        finalPointAlpha *= pointOpacity;
    }

    // Blend image color above point color
    fragColor = vec4(
        mix(finalShapeColor.rgb, finalImageColor.rgb, finalImageColor.a),
        finalPointAlpha
    );

    // Outline ring: band [outlineWidth × R, R], R = POINT_RING_SCALE × point radius, device px.
    // Core at least a ramp wide, centred on the band, ramp centred on both edges. A ring is an
    // interface mark: thinner than the ramp it is widened at full alpha, not dimmed.
    //
    //          inner R      outer R
    //   ────────░░┤░░████████░░├░░────────
    //            fade  core   fade
    if (isOutlined > 0.0) {
        // Sized from the drawn core (a shape under a pixel is drawn as one), inside the sprite,
        // which the hardware cap can clamp: the ring then tightens onto the body.
        float ringOuterPx = min(POINT_RING_SCALE * max(max(shapeSize, 1.0), imageSizeVarying), overallSize - EDGE_RAMP_PX) * 0.5;
        float ringInnerPx = outlineWidth * ringOuterPx;
        float ringCentrePx = (ringOuterPx + ringInnerPx) * 0.5;
        float ringHalfCorePx = max(ringOuterPx - ringInnerPx, EDGE_RAMP_PX) * 0.5;
        float rPx = length(pointCoord) * overallSize * 0.5;
        float ringAlpha = 1.0 - smoothstep(-EDGE_RAMP_PX * 0.5, EDGE_RAMP_PX * 0.5, abs(rPx - ringCentrePx) - ringHalfCorePx);
        coverage = max(coverage, ringAlpha);

        // Grey out the ring color when the point is greyed
        vec3 ringColor = resolvedRingColor.rgb;
        if (isGreyedOut > 0.0) {
            float blendFactor = 0.65;
            if (isDarkenGreyout > 0.0) {
                ringColor = mix(ringColor, vec3(0.2), blendFactor);
            } else {
                ringColor = mix(ringColor, max(backgroundColor.rgb, vec3(0.8)), blendFactor);
            }
        }

        float ringOpacity = ringAlpha * resolvedRingColor.a;
        // Source-over of the ring onto the fragment. A plain mix would tint the ring with a
        // transparent body's colour, and the blend would then apply the ring's alpha twice.
        float outAlpha = ringOpacity + fragColor.a * (1.0 - ringOpacity);
        vec3 outRgb = outAlpha > 0.0
            ? (ringColor * ringOpacity + fragColor.rgb * fragColor.a * (1.0 - ringOpacity)) / outAlpha
            : fragColor.rgb;
        fragColor = vec4(outRgb, outAlpha);
    }

    // Impostor sphere shading: light circle sprites as spheres (soft headlight
    // from the upper left) so overlapping points read as separate volumes.
    // gl_PointCoord's y is screen-down, so it's negated for the normal's up.
    if (sphereShading > 0.5 && pointShape < 0.5) {
        // Over the shape, not the sprite.
        float r2 = dot(shapeCoord, shapeCoord);
        vec3 sphereNormal = normalize(vec3(shapeCoord.x, -shapeCoord.y, sqrt(max(1.0 - r2, 0.0))));
        const vec3 lightDirection = vec3(-0.324443, 0.486664, 0.811107); // normalize(vec3(-0.4, 0.6, 1.0))
        float diffuse = 0.72 + 0.28 * max(dot(sphereNormal, lightDirection), 0.0);
        fragColor.rgb *= diffuse;
    }

    #ifdef SPACE_3D
    // Depth cueing: recede distant points toward the background (strength and
    // range computed per point in the vertex shader).
    fragColor.rgb = mix(fragColor.rgb, backgroundColor.rgb, depthFadeVarying);

    // Depth writes are enabled in 3D: the transparent corners of the point sprite
    // must not write depth, or they would punch invisible holes into points behind.
    // Test geometric coverage, not final alpha — pointOpacity/greyoutOpacity and the
    // point color's alpha apply uniformly across the sprite and must not make
    // low-opacity points disappear entirely.
    if (coverage < 0.33) {
        discard;
    }
    #endif

    // Occlusion culling (2D only; renderMode stays 0 in 3D): split every fragment
    // between the opaque core pass (depth-writing, unblended) and the blended
    // fringe pass. The same final-alpha rule runs in both passes so each fragment
    // renders exactly once.
    if (renderMode > 1.5) {
        if (fragColor.a >= OPAQUE_ALPHA_THRESHOLD) discard; // already drawn by core pass
    } else if (renderMode > 0.5) {
        if (fragColor.a < OPAQUE_ALPHA_THRESHOLD) discard;  // left for fringe pass
    }
}
`, xt = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec2 pointIndices;
in float sourceSize;
in float targetSize;
in vec4 sourceColor;
in vec4 targetColor;
in float shape;
in float imageIndex;
in float imageSize;
#ifndef SPACE_3D
// Position of this point in the render order: 0 is drawn first (bottom). 2D only:
// in 3D depth is the real perspective depth, so the attribute is not bound.
in float renderRank;
#endif
#ifdef USE_POINT_STROKES
in vec4 sourceStrokeColor;
in vec4 targetStrokeColor;
in float sourceStrokeWidth;
in float targetStrokeWidth;
#endif

#ifdef POINT_RING_COLORS
in vec4 pointRingColor;
#endif
out vec4 resolvedRingColor;

uniform sampler2D positionsTexture;
uniform sampler2D pointStatus;
uniform sampler2D exitTexture;
uniform sampler2D imageAtlasCoords;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform drawVertexUniforms {
  float ratio;
  mat4 transformationMatrix;
  float pointsTextureSize;
  float sizeScale;
  float spaceSize;
  vec2 screenSize;
  vec4 greyoutColor;
  vec4 backgroundColor;
  float scalePointsOnZoom;
  float maxPointSize;
  float isDarkenGreyout;
  float skipHighlighted;
  float skipGreyed;
  float hasImages;
  float imageCount;
  float imageAtlasCoordsTextureSize;
  float transitionProgress;
  float animateColors;
  float animateSizes;
  float pointsNumber;
  float pointDepthFade;
  float depthFadeNear;
  float depthFadeFar;
  float animatePositions;
  vec4 pointDefaultColor;
  float pointDefaultSize;
  float strokeContrast;
  float strokeDefaultShade;
  float strokeDefaultWidth;
  vec4 strokeDefaultColor;
  float animateStrokeColors;
  float animateStrokeWidths;
  vec4 ringDefaultColor;
  float ringDefaultShade;
  float ringContrast;
} drawVertex;

#define ratio drawVertex.ratio
#define transformationMatrix drawVertex.transformationMatrix
#define pointsTextureSize drawVertex.pointsTextureSize
#define sizeScale drawVertex.sizeScale
#define spaceSize drawVertex.spaceSize
#define screenSize drawVertex.screenSize
#define greyoutColor drawVertex.greyoutColor
#define backgroundColor drawVertex.backgroundColor
#define scalePointsOnZoom drawVertex.scalePointsOnZoom
#define maxPointSize drawVertex.maxPointSize
#define isDarkenGreyout drawVertex.isDarkenGreyout
#define skipHighlighted drawVertex.skipHighlighted
#define skipGreyed drawVertex.skipGreyed
#define hasImages drawVertex.hasImages
#define imageCount drawVertex.imageCount
#define imageAtlasCoordsTextureSize drawVertex.imageAtlasCoordsTextureSize
#define transitionProgress drawVertex.transitionProgress
#define animateColors drawVertex.animateColors
#define animateSizes drawVertex.animateSizes
#define pointsNumber drawVertex.pointsNumber
#define pointDepthFade drawVertex.pointDepthFade
#define depthFadeNear drawVertex.depthFadeNear
#define depthFadeFar drawVertex.depthFadeFar
#define animatePositions drawVertex.animatePositions
#define pointDefaultColor drawVertex.pointDefaultColor
#define pointDefaultSize drawVertex.pointDefaultSize
#define strokeContrast drawVertex.strokeContrast
#define strokeDefaultShade drawVertex.strokeDefaultShade
#define strokeDefaultWidth drawVertex.strokeDefaultWidth
#define strokeDefaultColor drawVertex.strokeDefaultColor
#define animateStrokeColors drawVertex.animateStrokeColors
#define animateStrokeWidths drawVertex.animateStrokeWidths
#define ringDefaultColor drawVertex.ringDefaultColor
#define ringDefaultShade drawVertex.ringDefaultShade
#define ringContrast drawVertex.ringContrast
#else
uniform float ratio;
uniform mat3 transformationMatrix;
uniform float pointsTextureSize;
uniform float sizeScale;
uniform float spaceSize;
uniform vec2 screenSize;
uniform vec4 greyoutColor;
uniform vec4 backgroundColor;
uniform float scalePointsOnZoom;
uniform float maxPointSize;
uniform float isDarkenGreyout;
uniform float skipHighlighted;
uniform float skipGreyed;
uniform float hasImages;
uniform float imageCount;
uniform float imageAtlasCoordsTextureSize;
uniform float transitionProgress;
uniform float animateColors;
uniform float animateSizes;
uniform float pointsNumber;
uniform float pointDepthFade;
uniform float depthFadeNear;
uniform float depthFadeFar;
uniform float animatePositions;
uniform vec4 pointDefaultColor;
uniform float pointDefaultSize;
uniform float strokeContrast;
uniform float strokeDefaultShade;
uniform float strokeDefaultWidth;
uniform vec4 strokeDefaultColor;
uniform float animateStrokeColors;
uniform float animateStrokeWidths;
uniform vec4 ringDefaultColor;
uniform float ringDefaultShade;
uniform float ringContrast;
#endif

out float pointShape;
out float isGreyedOut;
out float isOutlined;
out vec4 shapeColor;
out vec4 imageAtlasUV;
out float shapeSize;
out float imageSizeVarying;
out float overallSize;
flat out float vPointIndex;
out float depthFadeVarying;
// OKLab lightness steps share the stroke's hue-preserving gamut clamp.
vec3 shadeColor(vec3 fill, float direction, float contrast) {
  vec3 lab = srgbToOklab(fill);
  if (direction == 0.0) direction = lab.x > 0.6 ? -1.0 : 1.0;
  lab.x += direction * contrast;
  return oklabToSrgb(oklabClampChroma(lab));
}

#ifdef USE_POINT_STROKES
out vec4 strokeColor;
out float strokeWidthPx;

// Per-point stroke color. An explicit per-point color (no NaN channel) wins; otherwise the
// default: an explicit default color (shade 2), or a shade derived from the fill. A greyed-out
// point always gets the derived shade of its greyed fill, so the stroke fades with the point
// instead of staying a bright rim. Per point in the vertex stage: the color depends on nothing
// the fragment knows.
vec4 resolveStrokeColor(vec4 explicit, vec3 fill, float greyed) {
  if (greyed <= 0.0) {
    if (!any(isnan(explicit))) return explicit;
    if (strokeDefaultShade > 1.5) return strokeDefaultColor;
  }
  float direction = strokeDefaultShade > 1.5 ? 0.0 : strokeDefaultShade;
  return vec4(shadeColor(fill, direction, strokeContrast), 1.0);
}

// Per-point stroke width in CSS px; NaN = the config default.
float resolveStrokeWidth(float width) {
  return isnan(width) ? strokeDefaultWidth : width;
}
#endif

// \`pxPerUnit\` is the zoom factor: \`transformationMatrix[0][0]\` in 2D,
// perspective-attenuated \`pxPerSpaceUnit(...)\` in 3D. The size rule itself is the shared
// pointSize module, so drawing, picking and selection agree on it.
float calculatePointSize(float size, float pxPerUnit) {
  return pointSizePx(size, ratio, pxPerUnit, scalePointsOnZoom, maxPointSize);
}

// Read-time resolution of NaN channels — input arrays are used verbatim and never
// edited, so "use the default" stays encoded as NaN all the way to the GPU. A NaN
// resolves to the config default blended toward the exit default along the animated
// exit ramp (0 = present, 1 = gone), so the enter/exit fade of default-valued
// channels drives itself — no size/color transition needed for a removal. Explicit
// (real) values pass through. EXIT_DEFAULT_* are #defines injected from variables.ts,
// shared with the CPU resolvers (GraphData.getResolvedPoint*).
float resolveSize(float size, float exitRamp) {
  if (!isnan(size)) return size;
  return mix(pointDefaultSize, EXIT_DEFAULT_SIZE, exitRamp);
}

vec4 resolveColor(vec4 color, float exitRamp) {
  vec4 defaultColor = mix(pointDefaultColor, vec4(EXIT_DEFAULT_COLOR_CHANNEL), exitRamp);
  return mix(color, defaultColor, isnan(color));
}

void main() {
  vPointIndex = pointIndices.y * pointsTextureSize + pointIndices.x;
  ivec2 pointTexel = ivec2(pointIndices);

  // Read point status texture: R = greyout, G = outlined
  vec4 status = texelFetch(pointStatus, pointTexel, 0);
  isGreyedOut = status.r;
  isOutlined = status.g;
  float isHighlighted = (status.r == 0.0) ? 1.0 : 0.0;

  // Discard point based on rendering mode
  if (skipHighlighted > 0.0 && isHighlighted > 0.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }
  if (skipGreyed > 0.0 && isHighlighted <= 0.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  // Exit texture: R = previous absence, G = current absence (1 = absent). During a
  // position transition, blend R→G to animate the enter/exit; otherwise use G (the
  // settled current absence) so an unrelated color/size transition can't replay the
  // ramp. The caller drives the visual fade via setPointSizes/setPointColors; here
  // we only remove the point once it is fully gone.
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  float exit = animatePositions > 0.0
    ? mix(exitStatus.r, exitStatus.g, transitionProgress)
    : exitStatus.g;
  if (exit >= 1.0) {
    // Fully gone — skip. Also avoids using a NaN position on the snapped path.
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  // Position
  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);

  #ifdef SPACE_3D
  // 3D mode: transformationMatrix carries the camera's view-projection matrix.
  // World position (z stored in the texture's alpha channel) maps straight to
  // clip space; the GPU performs the perspective divide.
  vec4 clip = transformationMatrix * vec4(pointPosition.rg, pointPosition.a, 1.0);
  if (clip.w <= 0.0) {
    // Behind the camera — cull, or the perspective divide would mirror the position.
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }
  gl_Position = clip;
  // Depth cueing: 0 at the near edge of the scene sphere, up to \`pointDepthFade\`
  // at the far edge. clip.w is the eye-space distance under a perspective
  // projection; the range is the camera distance ± the fitted scene radius.
  depthFadeVarying = pointDepthFade * smoothstep(depthFadeNear, depthFadeFar, clip.w);
  float pxPerUnit = pxPerSpaceUnit(transformationMatrix, screenSize, clip.w);
  #else
  vec2 point = pointPosition.rg;

  // Transform point position to normalized device coordinates
  // Convert from space coordinates [0, spaceSize] to normalized [-1, 1]
  vec2 normalizedPosition = 2.0 * point / spaceSize - 1.0;

  // Apply aspect ratio correction - this is needed to map the square space to the rectangular screen
  // The transformation matrix handles zoom/pan, but we need this to handle aspect ratio
  normalizedPosition *= spaceSize / screenSize;

  #ifdef USE_UNIFORM_BUFFERS
  mat3 transformMat3 = mat3(transformationMatrix);
  vec3 finalPosition = transformMat3 * vec3(normalizedPosition, 1);
  #else
  vec3 finalPosition = transformationMatrix * vec3(normalizedPosition, 1);
  #endif
  // Depth encodes stacking order (2D only — the 3D branch above outputs real
  // perspective depth): later in the render order = drawn on top = nearer (smaller z).
  // The rank equals the point index unless setPointRenderOrder is used. Harmless when
  // depth testing is off (depthCompare 'always'); used by the occlusion-culling
  // core/fringe passes.
  float depthZ = 1.0 - 2.0 * (renderRank + 0.5) / max(pointsNumber, 1.0);
  gl_Position = vec4(finalPosition.rg, depthZ, 1.0);
  depthFadeVarying = 0.0;
  float pxPerUnit = transformationMatrix[0][0];
  #endif

  // Resolve NaN channels against the animated exit ramp before mixing — default
  // sizes/colors of an entering or leaving point fade with the ramp regardless of
  // whether a size/color transition is active.
  float pointSize = animateSizes > 0.0
    ? mix(resolveSize(sourceSize, exit), resolveSize(targetSize, exit), transitionProgress)
    : resolveSize(targetSize, exit);
  vec4 pointColor = animateColors > 0.0
    ? mix(resolveColor(sourceColor, exit), resolveColor(targetColor, exit), transitionProgress)
    : resolveColor(targetColor, exit);

  // Calculate sizes for shape and image
  float shapeSizeValue = calculatePointSize(pointSize * sizeScale, pxPerUnit);
  float imageSizeValue = calculatePointSize(imageSize * sizeScale, pxPerUnit);

  // A size of 0 draws nothing; the sprite below is never smaller than a pixel.
  if (max(shapeSizeValue, imageSizeValue) <= 0.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  // Use the larger of the shape, image, and 1-pixel minimum. The sprite is the shape's own size:
  // the ramp stays centred on the edge, and its outer half is clipped where the shape meets the
  // sprite's sides.
  float overallSizeValue = max(max(shapeSizeValue, 1.0), imageSizeValue);

  // Outlined: scale the drawn core (a shape is never under a pixel) to the ring size, then add
  // ramp room on both sides.
  if (isOutlined > 0.0) {
    overallSizeValue = POINT_RING_SCALE * max(max(shapeSizeValue, 1.0), imageSizeValue) + 2.0 * EDGE_RAMP_PX;
  }
  // Clamp to the hardware limit; the fragment shader preserves the shape size.
  overallSizeValue = min(overallSizeValue, maxPointSize * ratio);

  gl_PointSize = overallSizeValue;

  // Pass size information to fragment shader
  shapeSize = shapeSizeValue;
  imageSizeVarying = imageSizeValue;
  overallSize = overallSizeValue;

  resolvedRingColor = ringDefaultColor;
  if (isOutlined > 0.0) {
#ifdef POINT_RING_COLORS
    if (!any(isnan(pointRingColor))) resolvedRingColor = pointRingColor;
    else
#endif
    if (ringDefaultShade != 2.0) {
      resolvedRingColor = vec4(shadeColor(pointColor.rgb, ringDefaultShade, ringContrast), 1.0);
    }
  }

  shapeColor = pointColor;
  pointShape = shape;

  // Adjust color of greyed-out points
  if (isGreyedOut > 0.0) {
    if (greyoutColor[0] != -1.0) {
      shapeColor = greyoutColor;
    } else {
      // If greyoutColor is not set, make color lighter or darker based on isDarkenGreyout
      float blendFactor = 0.65;

      #ifdef USE_UNIFORM_BUFFERS
      if (isDarkenGreyout > 0.0) {
        shapeColor.rgb = mix(shapeColor.rgb, vec3(0.2), blendFactor);
      } else {
        shapeColor.rgb = mix(shapeColor.rgb, max(backgroundColor.rgb, vec3(0.8)), blendFactor);
      }
      #else
      if (isDarkenGreyout > 0.0) {
        shapeColor.rgb = mix(shapeColor.rgb, vec3(0.2), blendFactor);
      } else {
        shapeColor.rgb = mix(shapeColor.rgb, max(backgroundColor.rgb, vec3(0.8)), blendFactor);
      }
      #endif
    }
  }

  #ifdef USE_POINT_STROKES
  // Stroke: the per-point channels have their own transition properties, so a stroke change
  // never restarts the fill's transition (whose source buffer holds older colors) and vice versa.
  float strokeWidth = animateStrokeWidths > 0.0
    ? mix(resolveStrokeWidth(sourceStrokeWidth), resolveStrokeWidth(targetStrokeWidth), transitionProgress)
    : resolveStrokeWidth(targetStrokeWidth);
  strokeWidthPx = min(max(strokeWidth, 0.0) * ratio, shapeSizeValue * 0.5 * shapeInradius(shape) * STROKE_MAX_DEPTH);
  strokeColor = vec4(0.0);
  if (strokeWidthPx > 0.0 && shapeSizeValue >= strokeWidthPx) {
    strokeColor = animateStrokeColors > 0.0
      ? mix(resolveStrokeColor(sourceStrokeColor, shapeColor.rgb, isGreyedOut),
            resolveStrokeColor(targetStrokeColor, shapeColor.rgb, isGreyedOut), transitionProgress)
      : resolveStrokeColor(targetStrokeColor, shapeColor.rgb, isGreyedOut);
  }
  #endif

  #ifdef USE_UNIFORM_BUFFERS
  if (hasImages <= 0.0 || imageIndex < 0.0 || imageIndex >= imageCount) {
    imageAtlasUV = vec4(-1.0);
  } else {
    int atlasTexSize = int(imageAtlasCoordsTextureSize);
    int atlasCoordIndex = int(imageIndex);
    ivec2 atlasTexel = ivec2(atlasCoordIndex % atlasTexSize, atlasCoordIndex / atlasTexSize);
    vec4 atlasCoords = texelFetch(imageAtlasCoords, atlasTexel, 0);
    imageAtlasUV = atlasCoords;
  }
  #else
  if (hasImages <= 0.0 || imageIndex < 0.0 || imageIndex >= imageCount) {
    imageAtlasUV = vec4(-1.0);
  } else {
    int atlasTexSize = int(imageAtlasCoordsTextureSize);
    int atlasCoordIndex = int(imageIndex);
    ivec2 atlasTexel = ivec2(atlasCoordIndex % atlasTexSize, atlasCoordIndex / atlasTexSize);
    vec4 atlasCoords = texelFetch(imageAtlasCoords, atlasTexel, 0);
    imageAtlasUV = atlasCoords;
  }
  #endif
}
`, St = (
  /* glsl */
  `
vec3 srgbToLinear(vec3 c) {
  vec3 lo = c / 12.92;
  vec3 hi = pow((c + 0.055) / 1.055, vec3(2.4));
  return mix(lo, hi, step(0.04045, c));
}

vec3 linearToSrgb(vec3 c) {
  c = clamp(c, 0.0, 1.0);
  vec3 lo = c * 12.92;
  vec3 hi = 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055;
  return mix(lo, hi, step(0.0031308, c));
}

vec3 linearToOklab(vec3 c) {
  const mat3 rgbToLms = mat3(
    0.4122214708, 0.2119034982, 0.0883024619,
    0.5363325363, 0.6806995451, 0.2817188376,
    0.0514459929, 0.1073969566, 0.6299787005
  );
  const mat3 lmsToLab = mat3(
     0.2104542553,  1.9779984951,  0.0259040371,
     0.7936177850, -2.4285922050,  0.7827717662,
    -0.0040720468,  0.4505937099, -0.8086757660
  );
  vec3 lms = rgbToLms * c;
  lms = sign(lms) * pow(abs(lms), vec3(1.0 / 3.0)); // cube root, safe for tiny negatives
  return lmsToLab * lms;
}

vec3 oklabToLinear(vec3 lab) {
  const mat3 labToLms = mat3(
    1.0,           1.0,           1.0,
    0.3963377774, -0.1055613458, -0.0894841775,
    0.2158037573, -0.0638541728, -1.2914855480
  );
  const mat3 lmsToRgb = mat3(
     4.0767416621, -1.2684380046, -0.0041960863,
    -3.3077115913,  2.6097574011, -0.7034186147,
     0.2309699292, -0.3413193965,  1.7076147010
  );
  vec3 lms = labToLms * lab;
  return lmsToRgb * (lms * lms * lms);
}

vec3 srgbToOklab(vec3 srgb) { return linearToOklab(srgbToLinear(srgb)); }
vec3 oklabToSrgb(vec3 lab) { return linearToSrgb(oklabToLinear(lab)); }

bool isInSrgbGamut(vec3 linear) {
  const float eps = 1e-4;
  return all(greaterThanEqual(linear, vec3(-eps))) && all(lessThanEqual(linear, vec3(1.0 + eps)));
}

// Gamut mapping that keeps lightness and hue: scale chroma down until the color fits in
// sRGB. The grey axis (chroma 0) is always in gamut for L in 0..1, so the bisection always
// converges; 8 steps give a chroma scale accurate to 1/256.
vec3 oklabClampChroma(vec3 lab) {
  lab.x = clamp(lab.x, 0.0, 1.0);
  if (isInSrgbGamut(oklabToLinear(lab))) return lab;
  float lo = 0.0;
  float hi = 1.0;
  for (int i = 0; i < 8; i++) {
    float mid = 0.5 * (lo + hi);
    if (isInSrgbGamut(oklabToLinear(vec3(lab.x, lab.yz * mid)))) lo = mid; else hi = mid;
  }
  return vec3(lab.x, lab.yz * lo);
}
`
), Pt = {
  name: "oklab",
  vs: St,
  fs: St
}, Bn = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

uniform sampler2D positionsTexture;
uniform sampler2D pointSize;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform findPointsInRectUniforms {
  float sizeScale;
  float spaceSize;
  vec2 screenSize;
  float ratio;
  mat4 transformationMatrix;
  vec2 rect0;
  vec2 rect1;
  float scalePointsOnZoom;
  float maxPointSize;
} findPointsInRect;

#define sizeScale findPointsInRect.sizeScale
#define spaceSize findPointsInRect.spaceSize
#define screenSize findPointsInRect.screenSize
#define ratio findPointsInRect.ratio
#define transformationMatrix findPointsInRect.transformationMatrix
#define rect0 findPointsInRect.rect0
#define rect1 findPointsInRect.rect1
#define scalePointsOnZoom findPointsInRect.scalePointsOnZoom
#define maxPointSize findPointsInRect.maxPointSize
#else
uniform float sizeScale;
uniform float spaceSize;
uniform vec2 screenSize;
uniform float ratio;
uniform mat3 transformationMatrix;
uniform vec2 rect0;
uniform vec2 rect1;
uniform float scalePointsOnZoom;
uniform float maxPointSize;
#endif

out vec4 fragColor;

// The drawn size (draw-points.vert), so the selection footprint is the rendered point: a shape
// under a device pixel is drawn as one. In CSS px, the units of the rectangle and screenSize.
float pointSizeF(float size) {
  return max(pointSizePx(size, ratio, transformationMatrix[0][0], scalePointsOnZoom, maxPointSize), 1.0) / ratio;
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  // Texels beyond the point count carry index -1 — they are not points.
  if (pointPosition.b < 0.0) {
    fragColor = vec4(0.0);
    return;
  }
  // Skip absent (faded-out) points — never select a removed point. exit.G = absent.
  if (texelFetch(exitTexture, pointTexel, 0).g > 0.5) {
    fragColor = vec4(0.0);
    return;
  }
  vec2 p = 2.0 * pointPosition.rg / spaceSize - 1.0;
  p *= spaceSize / screenSize;
  #ifdef USE_UNIFORM_BUFFERS
  // Convert mat4 to mat3 for vec3 multiplication
  mat3 transformMat3 = mat3(transformationMatrix);
  vec3 final = transformMat3 * vec3(p, 1);
  #else
  vec3 final = transformationMatrix * vec3(p, 1);
  #endif

  vec4 pSize = texelFetch(pointSize, pointTexel, 0);
  float size = pSize.r * sizeScale;
  // A size of 0 draws nothing (draw-points.vert), so it is not selectable either.
  if (size <= 0.0) {
    fragColor = vec4(0.0);
    return;
  }

  float left = 2.0 * (rect0.x - 0.5 * pointSizeF(size)) / screenSize.x - 1.0;
  float right = 2.0 * (rect1.x + 0.5 * pointSizeF(size)) / screenSize.x - 1.0;
  float top =  2.0 * (rect0.y - 0.5 * pointSizeF(size)) / screenSize.y - 1.0;
  float bottom =  2.0 * (rect1.y + 0.5 * pointSizeF(size)) / screenSize.y - 1.0;

  fragColor = vec4(0.0, 0.0, pointPosition.r, pointPosition.g);
  if (final.x >= left && final.x <= right && final.y >= top && final.y <= bottom) {
    fragColor.r = 1.0;
  }
}

`, Un = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

uniform sampler2D positionsTexture;
uniform sampler2D polygonPathTexture; // Texture containing polygon path points
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform findPointsInPolygonUniforms {
  float spaceSize;
  vec2 screenSize;
  mat4 transformationMatrix;
  float polygonPathLength;
} findPointsInPolygon;

#define spaceSize findPointsInPolygon.spaceSize
#define screenSize findPointsInPolygon.screenSize
#define transformationMatrix findPointsInPolygon.transformationMatrix
#define polygonPathLength int(findPointsInPolygon.polygonPathLength)
#else
uniform int polygonPathLength;
uniform float spaceSize;
uniform vec2 screenSize;
uniform mat3 transformationMatrix;
#endif

out vec4 fragColor;

// Get a point from the polygon path texture at a specific index
vec2 getPolygonPoint(sampler2D pathTexture, int index, int pathLength) {
  if (index >= pathLength) return vec2(0.0);

  // The path is written row-major into a square texture. Ask the texture how wide it
  // is rather than re-deriving ceil(sqrt(pathLength)) — that duplicates the formula
  // the allocation used, and a local named textureSize would shadow this builtin.
  int width = textureSize(pathTexture, 0).x;

  vec4 pathData = texelFetch(pathTexture, ivec2(index % width, index / width), 0);

  return pathData.xy;
}

// Point-in-polygon algorithm using ray casting
bool pointInPolygon(vec2 point, sampler2D pathTexture, int pathLength) {
  bool inside = false;
  
  for (int i = 0; i < 2048; i++) {
    if (i >= pathLength) break;
    
    int j = (i + 1) % pathLength;
    
    vec2 pi = getPolygonPoint(pathTexture, i, pathLength);
    vec2 pj = getPolygonPoint(pathTexture, j, pathLength);
    
    if (((pi.y > point.y) != (pj.y > point.y)) &&
        (point.x < (pj.x - pi.x) * (point.y - pi.y) / (pj.y - pi.y) + pi.x)) {
      inside = !inside;
    }
  }
  
  return inside;
}

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  // Texels beyond the point count carry index -1 — they are not points.
  if (pointPosition.b < 0.0) {
    fragColor = vec4(0.0);
    return;
  }
  // Skip absent (faded-out) points — never select a removed point. exit.G = absent.
  if (texelFetch(exitTexture, pointTexel, 0).g > 0.5) {
    fragColor = vec4(0.0);
    return;
  }
  vec2 p = 2.0 * pointPosition.rg / spaceSize - 1.0;
  p *= spaceSize / screenSize;
  #ifdef USE_UNIFORM_BUFFERS
  // Convert mat4 to mat3 for vec3 multiplication
  mat3 transformMat3 = mat3(transformationMatrix);
  vec3 final = transformMat3 * vec3(p, 1);
  #else
  vec3 final = transformationMatrix * vec3(p, 1);
  #endif

  // Convert to screen coordinates for polygon check
  vec2 screenPos = (final.xy + 1.0) * screenSize / 2.0;
  
  fragColor = vec4(0.0, 0.0, pointPosition.r, pointPosition.g);
  
  // Check if point center is inside the polygon
  if (pointInPolygon(screenPos, polygonPathTexture, polygonPathLength)) {
    fragColor.r = 1.0;
  }
} `, _n = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform drawHighlightedUniforms {
  float size;
  mat4 transformationMatrix;
  float pointsTextureSize;
  float sizeScale;
  float spaceSize;
  vec2 screenSize;
  float scalePointsOnZoom;
  float pointIndex;
  float maxPointSize;
  vec4 color;
  float universalPointOpacity;
  float greyoutOpacity;
  float isDarkenGreyout;
  vec4 backgroundColor;
  vec4 greyoutColor;
  float width;
  float pixelRatio;
} drawHighlighted;

#define width drawHighlighted.width
#else
uniform float width;
uniform float pixelRatio;
#endif

in vec2 vertexPosition;
in float pointOpacity;
in vec3 rgbColor;
flat in float ringRadiusPx;
flat in float quadHalfPx;

out vec4 fragColor;

// Ring band [sqrt(width) × R, R], R the outer radius in device px (\`width\` is the inner
// edge as a squared radius). Core at least EDGE_RAMP_PX wide, centred on the band, ramp
// centred on both edges. A ring is an interface mark: thinner than the ramp it is widened
// at full alpha, not dimmed.
void main () {
  float rPx = length(vertexPosition) * quadHalfPx;
  float innerPx = sqrt(width) * ringRadiusPx;
  float centrePx = (ringRadiusPx + innerPx) * 0.5;
  float halfCorePx = max(ringRadiusPx - innerPx, EDGE_RAMP_PX) * 0.5;
  float ring = 1.0 - smoothstep(-EDGE_RAMP_PX * 0.5, EDGE_RAMP_PX * 0.5, abs(rPx - centrePx) - halfCorePx);
  fragColor = vec4(rgbColor, ring * pointOpacity);
}`, Nn = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec2 vertexCoord;

uniform sampler2D positionsTexture;
uniform sampler2D pointStatus;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform drawHighlightedUniforms {
  float size;
  mat4 transformationMatrix;
  float pointsTextureSize;
  float sizeScale;
  float spaceSize;
  vec2 screenSize;
  float scalePointsOnZoom;
  float pointIndex;
  float maxPointSize;
  vec4 color;
  float universalPointOpacity;
  float greyoutOpacity;
  float isDarkenGreyout;
  vec4 backgroundColor;
  vec4 greyoutColor;
  float width;
  float pixelRatio;
} drawHighlighted;

#define size drawHighlighted.size
#define pixelRatio drawHighlighted.pixelRatio
#define transformationMatrix drawHighlighted.transformationMatrix
#define pointsTextureSize drawHighlighted.pointsTextureSize
#define sizeScale drawHighlighted.sizeScale
#define spaceSize drawHighlighted.spaceSize
#define screenSize drawHighlighted.screenSize
#define scalePointsOnZoom drawHighlighted.scalePointsOnZoom
#define pointIndex drawHighlighted.pointIndex
#define maxPointSize drawHighlighted.maxPointSize
#define color drawHighlighted.color
#define universalPointOpacity drawHighlighted.universalPointOpacity
#define greyoutOpacity drawHighlighted.greyoutOpacity
#define isDarkenGreyout drawHighlighted.isDarkenGreyout
#define backgroundColor drawHighlighted.backgroundColor
#define greyoutColor drawHighlighted.greyoutColor
#else
uniform float size;
uniform mat3 transformationMatrix;
uniform float pointsTextureSize;
uniform float sizeScale;
uniform float spaceSize;
uniform vec2 screenSize;
uniform float scalePointsOnZoom;
uniform float pointIndex;
uniform float maxPointSize;
uniform vec4 color;
uniform float universalPointOpacity;
uniform float greyoutOpacity;
uniform float isDarkenGreyout;
uniform vec4 backgroundColor;
uniform vec4 greyoutColor;
uniform float width;
uniform float pixelRatio;
#endif
out vec2 vertexPosition;
out float pointOpacity;
out vec3 rgbColor;
// Ring outer radius and quad half-size, device px: the ring plus a full ramp per side.
flat out float ringRadiusPx;
flat out float quadHalfPx;

// \`pxPerUnit\` is the zoom factor: \`transformationMatrix[0][0]\` in 2D,
// perspective-attenuated \`pxPerSpaceUnit(...)\` in 3D. Mirrors draw-points.vert
// (without the \`ratio\` factor — this shader works in CSS pixels).
// The drawn size (draw-points.vert), so the ring follows it. \`size\` is a uniform here.
float calculatePointSize(float pointSize, float pxPerUnit) {
  return pointSizePx(pointSize, pixelRatio, pxPerUnit, scalePointsOnZoom, maxPointSize);
}

void main () {
  vertexPosition = vertexCoord;

  int pointTexSize = int(pointsTextureSize);
  int pointLinearIndex = int(pointIndex);
  // Integer % and / are undefined on a negative or zero operand, and pointIndex
  // defaults to -1 (no point highlighted). Nothing to draw in that case anyway.
  if (pointLinearIndex < 0 || pointTexSize <= 0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }
  ivec2 pointTexel = ivec2(pointLinearIndex % pointTexSize, pointLinearIndex / pointTexSize);

  // Don't draw a highlight/outline for an absent (faded-out) point. exit.G = absent.
  if (texelFetch(exitTexture, pointTexel, 0).g > 0.5) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);

  // A size of 0 has no ring; the quad below is never narrower than the ramp.
  if (size * sizeScale <= 0.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }

  rgbColor = color.rgb;
  pointOpacity = color.a * universalPointOpacity;
  vec4 greyoutStatus = texelFetch(pointStatus, pointTexel, 0);
  if (greyoutStatus.r > 0.0) {
    if (greyoutColor[0] != -1.0) {
      rgbColor = greyoutColor.rgb;
      pointOpacity = greyoutColor.a;
    } else {
      // If greyoutColor is not set, make color lighter or darker based on isDarkenGreyout
      float blendFactor = 0.65; // Controls how much to modify (0.0 = original, 1.0 = target color)
      
      #ifdef USE_UNIFORM_BUFFERS
      if (isDarkenGreyout > 0.0) {
        // Darken the color
        rgbColor = mix(rgbColor, vec3(0.2), blendFactor);
      } else {
        // Lighten the color
        rgbColor = mix(rgbColor, max(backgroundColor.rgb, vec3(0.8)), blendFactor);
      }
      #else
      if (isDarkenGreyout > 0.0) {
        // Darken the color
        rgbColor = mix(rgbColor, vec3(0.2), blendFactor);
      } else {
        // Lighten the color
        rgbColor = mix(rgbColor, max(backgroundColor.rgb, vec3(0.8)), blendFactor);
      }
      #endif
    }

    if (greyoutOpacity != -1.0) {
      pointOpacity *= greyoutOpacity;
    }
  }

  #ifdef SPACE_3D
  // 3D mode: project the point center with the view-projection matrix and
  // billboard the ring quad in screen space (pre-multiplied by w so the offset
  // survives the perspective divide).
  vec4 clip = transformationMatrix * vec4(pointPosition.rg, pointPosition.a, 1.0);
  if (clip.w <= 0.0) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    return;
  }
  float pxPerUnit = pxPerSpaceUnit(transformationMatrix, screenSize, clip.w);
  // Ring radius from the drawn core, device px: a shape under a device pixel is drawn as one.
  ringRadiusPx = max(calculatePointSize(size * sizeScale, pxPerUnit), 1.0) * POINT_RING_SCALE * 0.5;
  quadHalfPx = ringRadiusPx + EDGE_RAMP_PX;
  clip.xy += vertexCoord * (quadHalfPx / pixelRatio) * (2.0 / screenSize) * clip.w;
  gl_Position = clip;
  #else
  // Ring radius from the drawn core, device px: a shape under a device pixel is drawn as one.
  ringRadiusPx = max(calculatePointSize(size * sizeScale, transformationMatrix[0][0]), 1.0) * POINT_RING_SCALE * 0.5;
  quadHalfPx = ringRadiusPx + EDGE_RAMP_PX;
  float radius = quadHalfPx / pixelRatio / transformationMatrix[0][0];

  // Calculate point position in screen space
  vec2 a = pointPosition.xy;
  vec2 b = pointPosition.xy + vec2(0.0, radius);
  vec2 xBasis = b - a;
  vec2 yBasis = normalize(vec2(-xBasis.y, xBasis.x));
  vec2 pointPositionInScreenSpace = a + xBasis * vertexCoord.x + yBasis * radius * vertexCoord.y;

  // Transform point position to normalized device coordinates
  vec2 p = 2.0 * pointPositionInScreenSpace / spaceSize - 1.0;
  p *= spaceSize / screenSize;
  #ifdef USE_UNIFORM_BUFFERS
  mat3 transformMat3 = mat3(transformationMatrix);
  vec3 final = transformMat3 * vec3(p, 1);
  #else
  vec3 final = transformationMatrix * vec3(p, 1);
  #endif

  gl_Position = vec4(final.rg, 0, 1);
  #endif
}`, Mn = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec4 rgba;

out vec4 fragColor;

void main() {
  // Circular sprite: hover is radius-based, like the rendered point shape.
  vec2 fromCenter = 2.0 * gl_PointCoord - 1.0;
  if (dot(fromCenter, fromCenter) > 1.0) discard;
  fragColor = rgba;
}
`, En = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

// Fills the screen-space picking buffer: every point rasterizes its sprite at
// its projected screen position, carrying [index, x, y, z] to the fragment
// shader. Hover detection then only reads a small window of this buffer under
// the cursor — it never has to touch the point set again until the scene
// changes (see Points.updatePickingBuffer / Graph.findHoveredItem).
//
// In 3D candidates depth-test against each other so the nearest point wins;
// the two-pass highlight priority mirrors find-hovered semantics: the
// highlighted pass gets the nearer half of the depth range, so it beats the
// greyed pass, matching the two-pass draw order in 2D (greyed first).

in vec2 pointIndices;
in float size;
in float imageSize;

uniform sampler2D positionsTexture;
uniform sampler2D pointStatus;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform fillPickingBufferUniforms {
  float pointsTextureSize;
  float sizeScale;
  float spaceSize;
  vec2 screenSize;
  float ratio;
  float pickingPixelRatio;
  mat4 transformationMatrix;
  float scalePointsOnZoom;
  float maxPointSize;
  float skipHighlighted;
  float skipGreyed;
  float pointDefaultSize;
} fillPickingBuffer;

#define pointsTextureSize fillPickingBuffer.pointsTextureSize
#define sizeScale fillPickingBuffer.sizeScale
#define spaceSize fillPickingBuffer.spaceSize
#define screenSize fillPickingBuffer.screenSize
#define ratio fillPickingBuffer.ratio
#define pickingPixelRatio fillPickingBuffer.pickingPixelRatio
#define transformationMatrix fillPickingBuffer.transformationMatrix
#define scalePointsOnZoom fillPickingBuffer.scalePointsOnZoom
#define maxPointSize fillPickingBuffer.maxPointSize
#define skipHighlighted fillPickingBuffer.skipHighlighted
#define skipGreyed fillPickingBuffer.skipGreyed
#define pointDefaultSize fillPickingBuffer.pointDefaultSize
#else
uniform float pointsTextureSize;
uniform float sizeScale;
uniform float spaceSize;
uniform vec2 screenSize;
uniform float ratio;
uniform float pickingPixelRatio;
uniform mat3 transformationMatrix;
uniform float scalePointsOnZoom;
uniform float maxPointSize;
uniform float skipHighlighted;
uniform float skipGreyed;
uniform float pointDefaultSize;
#endif

out vec4 rgba;

// Keep tiny points pickable: below this sprite footprint (in picking-buffer
// pixels) a point could fall between the buffer's texels.
const float minPickingSize = 2.0;

// The drawn size (draw-points.vert), so the pickable footprint is the rendered point.
float calculatePointSize(float size, float pxPerUnit) {
  return pointSizePx(size, ratio, pxPerUnit, scalePointsOnZoom, maxPointSize);
}

void main() {
  // Fully clipped: a skipped point must not rasterize anywhere in the buffer.
  rgba = vec4(-1.0);
  gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
  gl_PointSize = 1.0;

  ivec2 pointTexel = ivec2(pointIndices);

  // Skip absent (faded-out) points so picking never lands on a removed one. Their
  // size/position may still look hittable mid-fade (only alpha faded), so the exit
  // status is the reliable signal. exit.G = current absence.
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) return;

  vec4 greyoutStatus = texelFetch(pointStatus, pointTexel, 0);
  float isHighlighted = (greyoutStatus.r == 0.0) ? 1.0 : 0.0;

  if (skipHighlighted > 0.0 && isHighlighted > 0.0) return;
  if (skipGreyed > 0.0 && isHighlighted <= 0.0) return;

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);

  #ifdef SPACE_3D
  // 3D mode: same projection as draw-points.vert (z in the texture's alpha channel).
  vec4 clip = transformationMatrix * vec4(pointPosition.rg, pointPosition.a, 1.0);
  if (clip.w <= 0.0) return; // behind the camera — never a pick candidate
  float pxPerUnit = pxPerSpaceUnit(transformationMatrix, screenSize, clip.w);
  vec2 ndc = clip.xy / clip.w;
  #else
  vec2 point = pointPosition.rg;

  vec2 normalizedPosition = 2.0 * point / spaceSize - 1.0;
  normalizedPosition *= spaceSize / screenSize;

  #ifdef USE_UNIFORM_BUFFERS
  mat3 transformMat3 = mat3(transformationMatrix);
  vec3 finalPosition = transformMat3 * vec3(normalizedPosition, 1);
  #else
  vec3 finalPosition = transformationMatrix * vec3(normalizedPosition, 1);
  #endif
  float pxPerUnit = transformationMatrix[0][0];
  vec2 ndc = finalPosition.xy;
  #endif

  // Resolve a NaN size at read time. The absent-point guard above already returned,
  // so a NaN here means "use the config default".
  float resolvedSize = isnan(size) ? pointDefaultSize : size;

  float shapeSizeValue = calculatePointSize(resolvedSize * sizeScale, pxPerUnit);
  float imageSizeValue = calculatePointSize(imageSize * sizeScale, pxPerUnit);
  // A size of 0 draws nothing (draw-points.vert), so it is not hoverable either.
  if (max(shapeSizeValue, imageSizeValue) <= 0.0) return;
  // Device px → CSS px → picking-buffer px (the buffer is smaller than the screen)
  float spriteSize = max(shapeSizeValue, imageSizeValue) / ratio * pickingPixelRatio;

  float index = pointIndices.g * pointsTextureSize + pointIndices.r;
  rgba = vec4(index, pointPosition.rg, pointPosition.a);
  gl_PointSize = max(spriteSize, minPickingSize);

  #ifdef SPACE_3D
  // Nearest-wins: candidates depth-test against each other. The highlighted
  // pass (skipGreyed == 1) gets the nearer half of the depth range so it keeps
  // priority over the greyed pass, matching the 2D two-pass order.
  float depth01 = clamp(clip.z / clip.w * 0.5 + 0.5, 0.0, 1.0);
  float priority = (skipHighlighted > 0.0) ? 0.5 : 0.0;
  gl_Position = vec4(ndc, (priority + 0.5 * depth01) * 2.0 - 1.0, 1.0);
  #else
  // 2D: later points overwrite earlier ones (depth test off), matching draw order.
  gl_Position = vec4(ndc, 0.0, 1.0);
  #endif
}
`, yt = `// A point's size in device pixels: the size (CSS px) by the pixel ratio and the zoom — 1:1 with
// scalePointsOnZoom, otherwise held near constant — capped at the hardware sprite limit.
// pxPerUnit is the zoom scale. Module code precedes each shader's own uniforms, so they come in
// as parameters.
float pointSizePx(float size, float ratio, float pxPerUnit, float scalePointsOnZoom, float maxPointSize) {
  float zoom = scalePointsOnZoom > 0.0 ? pxPerUnit : min(5.0, max(1.0, pxPerUnit * 0.01));
  return min(size * ratio * zoom, maxPointSize * ratio);
}
`, Se = {
  name: "pointSize",
  vs: yt,
  fs: yt
}, On = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec4 rgba;

out vec4 fragColor;

void main() {
  fragColor = rgba;
}`, Vn = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

in vec2 pointIndices;

uniform sampler2D positionsTexture;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform fillSampledPointsUniforms {
  float pointsTextureSize;
  mat4 transformationMatrix;
  float spaceSize;
  vec2 screenSize;
} fillSampledPoints;

#define pointsTextureSize fillSampledPoints.pointsTextureSize
#define transformationMatrix fillSampledPoints.transformationMatrix
#define spaceSize fillSampledPoints.spaceSize
#define screenSize fillSampledPoints.screenSize
#else
uniform float pointsTextureSize;
uniform float spaceSize;
uniform vec2 screenSize;
uniform mat3 transformationMatrix;
#endif

out vec4 rgba;

void main() {
  ivec2 pointTexel = ivec2(pointIndices);

  // Keep absent (faded-out) points out of the sample. exit.G = current absence.
  if (texelFetch(exitTexture, pointTexel, 0).g > 0.5) {
    rgba = vec4(0.0);
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    return;
  }

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  float index = pointIndices.g * pointsTextureSize + pointIndices.r;

  #ifdef SPACE_3D
  // 3D mode: project with the camera's view-projection matrix (z in the texture's
  // alpha channel). The second channel carries z instead of the constant validity
  // flag — validity is index >= 0 (the pass clears the FBO to -1).
  vec4 clip = transformationMatrix * vec4(pointPosition.rg, pointPosition.a, 1.0);
  if (clip.w <= 0.0) {
    // Behind the camera — keep the vertex off the sampling grid.
    rgba = vec4(-1.0);
    gl_Position = vec4(2.0, 2.0, 0.0, 1.0);
    gl_PointSize = 1.0;
    return;
  }
  vec2 pointScreenPosition = (clip.xy / clip.w + 1.0) * screenSize / 2.0;
  rgba = vec4(index, pointPosition.a, pointPosition.xy);
  #else
  vec2 p = 2.0 * pointPosition.rg / spaceSize - 1.0;
  p *= spaceSize / screenSize;
  #ifdef USE_UNIFORM_BUFFERS
  // Convert mat4 to mat3 for vec3 multiplication
  mat3 transformMat3 = mat3(transformationMatrix);
  vec3 final = transformMat3 * vec3(p, 1);
  #else
  vec3 final = transformationMatrix * vec3(p, 1);
  #endif

  vec2 pointScreenPosition = (final.xy + 1.0) * screenSize / 2.0;
  rgba = vec4(index, 1.0, pointPosition.xy);
  #endif

  float i = (pointScreenPosition.x + 0.5) / screenSize.x;
  float j = (pointScreenPosition.y + 0.5) / screenSize.y;
  gl_Position = vec4(2.0 * vec2(i, j) - 1.0, 0.0, 1.0);

  gl_PointSize = 1.0;
}`, Wn = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

uniform sampler2D positionsTexture;
uniform sampler2D velocity;
uniform sampler2D pinnedStatusTexture;
uniform sampler2D exitTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform updatePositionUniforms {
  float friction;
  float spaceSize;
} updatePosition;

#define friction updatePosition.friction
#define spaceSize updatePosition.spaceSize
#else
uniform float friction;
uniform float spaceSize;
#endif

out vec4 fragColor;

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);
  vec4 pointVelocity = texelFetch(velocity, pointTexel, 0);

  // Check if point is pinned
  // pinnedStatusTexture has the same size and layout as positionsTexture
  // Each pixel corresponds to a point: red channel > 0.5 means the point is pinned
  vec4 pinnedStatus = texelFetch(pinnedStatusTexture, pointTexel, 0);
  
  // If pinned, don't update position
  if (pinnedStatus.r > 0.5) {
    fragColor = pointPosition;
    return;
  }

  // If absent (current absence = exit.G), leave it untouched — don't integrate or
  // clamp it (clamping NaN is undefined and could resurrect the point at (0,0)).
  vec4 exitStatus = texelFetch(exitTexture, pointTexel, 0);
  if (exitStatus.g > 0.5) {
    fragColor = pointPosition;
    return;
  }

  vec3 speed = pointVelocity.rgb;
#ifndef SPACE_3D
  speed.z = 0.0;
#endif
  uvec3 exponent = floatBitsToUint(speed) & 0x7f800000u;
  if (any(equal(exponent, uvec3(0x7f800000u)))) {
    fragColor = pointPosition;
    return;
  }
  float largestVelocity = max(max(abs(speed.x), abs(speed.y)), abs(speed.z));
  float largestStep = largestVelocity * abs(friction);
  vec3 displacement = speed * friction;
  if (largestStep > 0.5 * spaceSize) {
    // Scale before taking the length so even a very large finite force cannot overflow it.
    vec3 scaled = largestVelocity > 1.0e30 ? speed * 1.0e-30 : speed;
    vec3 direction = scaled / max(max(abs(scaled.x), abs(scaled.y)), abs(scaled.z)) * sign(friction);
    float directionLength = length(direction);
    if (largestStep > spaceSize / directionLength) displacement = direction * (spaceSize / directionLength);
  }
  pointPosition.rg += displacement.xy;
#ifdef SPACE_3D
  pointPosition.a += displacement.z;
#endif

  fragColor = pointPosition;
}`, Gn = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

uniform sampler2D sourceTexture;
uniform sampler2D targetTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform interpolatePositionUniforms {
  float progress;
} interpolatePosition;

#define progress interpolatePosition.progress
#else
uniform float progress;
#endif

out vec4 fragColor;

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 source = texelFetch(sourceTexture, pointTexel, 0);
  vec4 target = texelFetch(targetTexture, pointTexel, 0);
  // NaN means absent (ingest normalizes half-NaN to full-NaN, so checking one
  // channel suffices). Hold the real side so the point stays put while it fades,
  // never interpolating to/from NaN:
  //   · exiting  (target NaN): freeze at source.
  //   · entering (source NaN): appear at target (no slide in from NaN).
  // Alpha holds the z coordinate (0 in 2D mode) and must be held with x/y.
  vec3 src = isnan(source.r) ? vec3(target.rg, target.a) : vec3(source.rg, source.a);
  vec3 tgt = isnan(target.r) ? src : vec3(target.rg, target.a);
  vec3 position = mix(src, tgt, progress);
  fragColor = vec4(position.xy, source.b, position.z);
}
`, Hn = `#version 300 es
#ifdef GL_ES
precision highp float;
// Fragment shaders default int to mediump, guaranteed only to 32767 —
// point indices go far higher.
precision highp int;
#endif

uniform sampler2D positionsTexture;
uniform sampler2D trackedIndices;

out vec4 fragColor;

void main() {
  ivec2 trackedTexel = ivec2(gl_FragCoord.xy);

  // The table holds raw point indices (-1 = unused slot). The texel is derived
  // here, from the width the positions texture has right now — the grid relayouts
  // when the point count changes, so a texel computed at bake time would keep
  // addressing the old layout. textureSize() is valid here because this shader
  // samples positionsTexture itself.
  float index = texelFetch(trackedIndices, trackedTexel, 0).r;
  if (index < 0.0) discard;

  int i = int(index);
  int w = textureSize(positionsTexture, 0).x;
  // An index past the point count fetches out of range and yields zeros; the
  // CPU readback owns range validation and drops such entries.
  vec4 pointPosition = texelFetch(positionsTexture, ivec2(i % w, i / w), 0);

  // Blue carries the z coordinate (stored in the position texture's alpha; 0 in 2D mode).
  fragColor = vec4(pointPosition.rg, pointPosition.a, 1.0);
}
`, qn = `#version 300 es
#ifdef GL_ES
precision highp float;
#endif

uniform sampler2D positionsTexture;

#ifdef USE_UNIFORM_BUFFERS
layout(std140) uniform dragPointUniforms {
  vec4 mousePos; // [x, y, z, unused] — z is only consumed in 3D mode
  float index;
} dragPoint;

#define mousePos dragPoint.mousePos
#define index dragPoint.index
#else
uniform vec4 mousePos;
uniform float index;
#endif

out vec4 fragColor;

void main() {
  ivec2 pointTexel = ivec2(gl_FragCoord.xy);

  vec4 pointPosition = texelFetch(positionsTexture, pointTexel, 0);

  // Check if a point is being dragged
  if (index >= 0.0 && index == pointPosition.b) {
    pointPosition.rg = mousePos.rg;
    #ifdef SPACE_3D
    // The z coordinate lives in the position alpha channel.
    pointPosition.a = mousePos.b;
    #endif
  }

  fragColor = pointPosition;
}`;
function Xn(h, e = 16384) {
  if (!(h != null && h.length))
    return null;
  let t = 0;
  for (const l of h) {
    const c = Math.max(l.width, l.height);
    c > t && (t = c);
  }
  if (t === 0)
    return console.warn("Invalid image dimensions: all images have zero width or height"), null;
  const i = t, n = Math.ceil(Math.sqrt(h.length));
  let s = n * t, o = 1;
  s > e && (o = e / s, t = Math.max(1, Math.floor(t * o)), s = Math.max(1, Math.floor(s * o)), console.warn(
    `🖼️  Atlas scaling required: Original size ${(i * n).toLocaleString()}px exceeds WebGL limit ${e.toLocaleString()}px. Scaling down to ${s.toLocaleString()}px (${Math.round(o * 100)}% of original quality)`
  ));
  const r = new Uint8Array(s * s * 4).fill(0), a = new Float32Array(n * n * 4).fill(-1);
  for (const [l, c] of h.entries()) {
    const d = c.width, u = c.height;
    if (d === 0 || u === 0)
      continue;
    const f = Math.min(1, t / Math.max(d, u)), p = Math.floor(d * f), m = Math.floor(u * f), g = Math.floor(l / n), x = l % n * t, k = g * t;
    a[l * 4] = x / s, a[l * 4 + 1] = k / s, a[l * 4 + 2] = (x + p) / s, a[l * 4 + 3] = (k + m) / s;
    for (let b = 0; b < m; b++)
      for (let I = 0; I < p; I++) {
        const A = Math.floor(I * (d / p)), R = (Math.floor(b * (u / m)) * d + A) * 4, _ = ((k + b) * s + (x + I)) * 4;
        r[_] = c.data[R] ?? 0, r[_ + 1] = c.data[R + 1] ?? 0, r[_ + 2] = c.data[R + 2] ?? 0, r[_ + 3] = c.data[R + 3] ?? 255;
      }
  }
  return {
    atlasData: r,
    atlasSize: s,
    atlasCoords: a,
    atlasCoordsSize: n
  };
}
function ce(h, e) {
  return h === 1 / 0 ? e : h === -1 / 0 ? 0 : h;
}
function jn(h, e, t, i = 2, n = E.spaceSize) {
  const s = e * e, o = new Float32Array(s * 4), r = h ? t : 0;
  for (let a = r; a < s; ++a)
    o[a * 4 + 2] = -1;
  if (!h) return o;
  for (let a = 0; a < t; ++a) {
    const l = ie(h, a, i);
    o[a * 4 + 0] = l ? NaN : ce(h[a * i + 0], n), o[a * 4 + 1] = l ? NaN : ce(h[a * i + 1], n), o[a * 4 + 2] = a, l ? o[a * 4 + 3] = NaN : o[a * 4 + 3] = i === 3 ? ce(h[a * 3 + 2], n) : 0;
  }
  return o;
}
function Zn(h, e, t, i, n) {
  const s = n * n, o = new Float32Array(s * 4);
  for (let r = i; r < s; r += 1)
    o[r * 4 + 2] = -1;
  for (let r = 0; r < t; r += 1)
    o[r * 4 + 0] = h[r * 4 + 0], o[r * 4 + 1] = h[r * 4 + 1], o[r * 4 + 2] = r, o[r * 4 + 3] = h[r * 4 + 3];
  for (let r = t; r < i; r += 1)
    o[r * 4 + 0] = e[r * 4 + 0], o[r * 4 + 1] = e[r * 4 + 1], o[r * 4 + 2] = r, o[r * 4 + 3] = e[r * 4 + 3];
  return o;
}
const Ne = 0.5, Yn = 1536, M = 9, Ye = {
  blend: !0,
  blendColorOperation: "add",
  blendColorSrcFactor: "src-alpha",
  blendColorDstFactor: "one-minus-src-alpha",
  blendAlphaOperation: "add",
  blendAlphaSrcFactor: "one",
  blendAlphaDstFactor: "one-minus-src-alpha"
}, Me = {
  ...T,
  ...Ye,
  depthWriteEnabled: !1,
  depthCompare: "always"
}, kt = {
  ...T,
  ...Ye,
  depthWriteEnabled: !0,
  depthCompare: "less-equal"
}, Kn = {
  ...T,
  blend: !1,
  depthWriteEnabled: !0,
  depthCompare: "less"
}, bt = {
  ...T,
  ...Ye,
  depthWriteEnabled: !1,
  depthCompare: "less"
};
class $n extends Y {
  constructor() {
    super(...arguments), this.pointListVersion = 0, this.trackers = /* @__PURE__ */ new Set(), this.positionVersion = 0, this.isPickingBufferStale = !0, this.imageCount = 0, this.areClusterCentroidsUpToDate = !1, this.stepVersion = 0, this.lastTrackedReadStep = -1, this.areStrokeWidthsResolved = !1, this.sourceStrokeWidthIsPositive = !1, this.sourceStrokeWidthUsesDefault = !1, this.targetStrokeWidthIsPositive = !1, this.targetStrokeWidthUsesDefault = !1, this.isTrackedReadbackRequested = !1, this.isPositionsUpToDate = !1, this.programsSpaceDimensions = 2, this.hasAnyAbsentPoint = !1, this.programsHaveRingColors = !1, this.polygonPathLength = 0, this.isOcclusionCullingActive = !1, this.transitionProgress = 1, this.shouldAnimatePointColors = !1, this.shouldAnimatePointSizes = !1, this.shouldAnimateStrokeColors = !1, this.shouldAnimateStrokeWidths = !1, this.shouldAnimatePointPositions = !1;
  }
  /** Whether an async pick readback is awaiting its GPU fence (the render loop must keep polling). */
  get isPickInFlight() {
    var e;
    return ((e = this.pickingReadback) == null ? void 0 : e.inFlight) ?? !1;
  }
  /** Whether a non-blocking tracked-positions readback is still awaiting the GPU. */
  get hasPendingTrackedReadback() {
    var e;
    for (const t of this.trackers) if (t.hasPendingReadback) return !0;
    return ((e = this.trackedPositionsReadback) == null ? void 0 : e.inFlight) ?? !1;
  }
  /** Whether the GPU has yet to reach a pick or tracked-positions copy in flight. */
  get isReadbackPending() {
    var e, t;
    for (const i of this.trackers) if (i.isReadbackPending) return !0;
    return (((e = this.pickingReadback) == null ? void 0 : e.isPending) ?? !1) || (((t = this.trackedPositionsReadback) == null ? void 0 : t.isPending) ?? !1);
  }
  updatePositions() {
    var g, v;
    this.pointListVersion++;
    const { device: e, store: t, data: i, config: { rescalePositions: n, enableSimulation: s } } = this, { pointsTextureSize: o } = t;
    if (!o || !i.pointPositions || i.pointsNumber === void 0) return !1;
    let r = n;
    n === void 0 && !s && (r = !0), this.shouldSkipRescale && (r = !1), r ? this.rescaleInitialNodePositions() : this.shouldSkipRescale || (this.scaleX = void 0, this.scaleY = void 0), this.shouldSkipRescale = void 0;
    const a = i.sourcePointsNumber, l = i.targetPointsNumber, c = a === l, d = ((g = this.transition) == null ? void 0 : g.isPendingFor(F.Positions)) === !0 && // Resolve through the transition's own rule so predicting animate vs. snap
    // always matches what `start()` will do (render's per-call override included).
    (((v = this.transition) == null ? void 0 : v.duration) ?? this.config.transitionDuration) > 0 && !!this.currentPositionTexture, u = jn(i.pointPositions, o, l, i.pointDimensions, t.adjustedSpaceSize);
    let f;
    if (d && (this.createTransitionResources(), this.sourcePositionTexture && this.targetPositionTexture)) {
      if (c) {
        const x = this.currentPositionTexture;
        if (x && !x.destroyed) {
          const k = this.device.createCommandEncoder();
          k.copyTextureToTexture({
            sourceTexture: x,
            destinationTexture: this.sourcePositionTexture,
            width: o,
            height: o
          }), this.device.submit(k.finish());
        }
      } else if (this.currentPositionFbo) {
        const x = N(e, this.currentPositionFbo);
        f = Zn(
          x,
          u,
          Math.min(a, l),
          l,
          o
        ), this.writePositionTexture(this.sourcePositionTexture, f, o);
      } else
        this.writePositionTexture(this.sourcePositionTexture, u, o);
      this.writePositionTexture(this.targetPositionTexture, u, o);
    }
    this.ensurePositionTextures(o), d ? f && (this.writePositionTexture(this.currentPositionTexture, f, o), this.writePositionTexture(this.previousPositionTexture, f, o)) : (this.writePositionTexture(this.currentPositionTexture, u, o), this.writePositionTexture(this.previousPositionTexture, u, o)), this.areClusterCentroidsUpToDate = !1, this.isPositionsUpToDate = !1, this.positionVersion++, this.config.enableSimulation && this.ensureSimulationResources(), !this.searchTexture || this.searchTexture.width !== o || this.searchTexture.height !== o ? (this.searchTexture && !this.searchTexture.destroyed && this.searchTexture.destroy(), this.searchFbo && !this.searchFbo.destroyed && this.searchFbo.destroy(), this.searchTexture = e.createTexture({
      width: o,
      height: o,
      format: "rgba32float"
    }), this.searchTexture.copyImageData({
      data: u,
      bytesPerRow: C("rgba32float", o),
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.searchFbo = e.createFramebuffer({
      width: o,
      height: o,
      colorAttachments: [this.searchTexture]
    })) : this.searchTexture.copyImageData({
      data: u,
      bytesPerRow: C("rgba32float", o),
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.isPickingBufferStale = !0, this.discardPendingPick();
    const p = be(t.pointsTextureSize), m = p.byteLength;
    return !this.drawPointIndices || this.drawPointIndices.byteLength !== m ? (this.drawPointIndices && !this.drawPointIndices.destroyed && this.drawPointIndices.destroy(), this.drawPointIndices = e.createBuffer({
      data: p,
      usage: P.VERTEX | P.COPY_DST
    })) : this.drawPointIndices.write(p), this.drawCommand && this.drawCommand.setAttributes({
      pointIndices: this.drawPointIndices
    }), this.drawCoreCommand && this.drawCoreCommand.setAttributes({
      pointIndices: this.drawPointIndices
    }), this.updateRenderOrder(), !this.hoveredPointIndices || this.hoveredPointIndices.byteLength !== m ? (this.hoveredPointIndices && !this.hoveredPointIndices.destroyed && this.hoveredPointIndices.destroy(), this.hoveredPointIndices = e.createBuffer({
      data: p,
      usage: P.VERTEX | P.COPY_DST
    })) : this.hoveredPointIndices.write(p), !this.sampledPointIndices || this.sampledPointIndices.byteLength !== m ? (this.sampledPointIndices && !this.sampledPointIndices.destroyed && this.sampledPointIndices.destroy(), this.sampledPointIndices = e.createBuffer({
      data: p,
      usage: P.VERTEX | P.COPY_DST
    })) : this.sampledPointIndices.write(p), this.fillSampledPointsFboCommand && this.fillSampledPointsFboCommand.setAttributes({
      pointIndices: this.sampledPointIndices
    }), this.updatePointStatus(), this.updatePinnedStatus(), this.updateExit(), this.updateSampledPointsGrid(), d || this.trackPoints(), d;
  }
  initPrograms() {
    var r, a, l, c, d;
    const { device: e, config: t, store: i, data: n } = this;
    (!this.areStrokeWidthsResolved || this.hasStrokes() && !this.targetStrokeWidthBuffer) && this.updateStrokeWidth(), this.hasStrokes() && !this.targetStrokeColorBuffer && this.updateStrokeColor();
    const s = this.hasStrokes(), o = !!this.ringColorBuffer;
    (this.programsHaveStrokes !== s || this.programsHaveRingColors !== o) && (this.programsHaveStrokes = s, this.programsHaveRingColors = o, (r = this.drawCommand) == null || r.destroy(), this.drawCommand = void 0, (a = this.drawCoreCommand) == null || a.destroy(), this.drawCoreCommand = void 0, this.isOcclusionCullingActive = !1, s || this.destroyStrokeBuffers()), this.programsSpaceDimensions !== i.spaceDimensions && (this.programsSpaceDimensions = i.spaceDimensions, this.drawCommand && (this.drawCommand.destroy(), this.drawCommand = void 0), this.drawCoreCommand && (this.drawCoreCommand.destroy(), this.drawCoreCommand = void 0), this.isOcclusionCullingActive = !1, this.fillPickingBufferCommand && (this.fillPickingBufferCommand.destroy(), this.fillPickingBufferCommand = void 0), this.isPickingBufferStale = !0, this.drawHighlightedCommand && (this.drawHighlightedCommand.destroy(), this.drawHighlightedCommand = void 0), this.fillSampledPointsFboCommand && (this.fillSampledPointsFboCommand.destroy(), this.fillSampledPointsFboCommand = void 0), this.updatePositionCommand && (this.updatePositionCommand.destroy(), this.updatePositionCommand = void 0), this.dragPointCommand && (this.dragPointCommand.destroy(), this.dragPointCommand = void 0)), (!this.imageAtlasCoordsTexture || !this.imageAtlasTexture) && this.createAtlas(), this.targetColorBuffer || this.updateColor(), this.targetSizeBuffer || this.updateSize(), this.exitTexture || this.updateExit(), this.shapeBuffer || this.updateShape(), this.imageIndicesBuffer || this.updateImageIndices(), this.imageSizesBuffer || this.updateImageSizes(), this.renderRankBuffer || this.updateRenderOrder(), this.pointStatusTexture || this.updatePointStatus(), t.enableSimulation && this.ensureUpdatePositionProgram(), this.dragPointVertexCoordBuffer || (this.dragPointVertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.dragPointUniformStore || (this.dragPointUniformStore = new z(e, {
      dragPointUniforms: {
        uniformTypes: {
          // Order MUST match shader declaration order (std140 layout)
          mousePos: "vec4<f32>",
          index: "f32"
        },
        defaultUniforms: {
          mousePos: [0, 0, 0, 0],
          index: ((l = i.hoveredPoint) == null ? void 0 : l.index) ?? -1
        }
      }
    })), this.dragPointCommand || (this.dragPointCommand = new D(e, {
      fs: qn,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.dragPointVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...i.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        dragPointUniforms: this.dragPointUniformStore.getManagedUniformBuffer("dragPointUniforms")
        // All texture bindings will be set dynamically in drag() method
      },
      parameters: T
    })), this.drawUniformStore || (this.drawUniformStore = new z(e, {
      drawVertexUniforms: {
        uniformTypes: {
          // Order MUST match shader declaration order (std140 layout)
          ratio: "f32",
          transformationMatrix: "mat4x4<f32>",
          pointsTextureSize: "f32",
          sizeScale: "f32",
          spaceSize: "f32",
          screenSize: "vec2<f32>",
          greyoutColor: "vec4<f32>",
          backgroundColor: "vec4<f32>",
          scalePointsOnZoom: "f32",
          maxPointSize: "f32",
          isDarkenGreyout: "f32",
          skipHighlighted: "f32",
          skipGreyed: "f32",
          hasImages: "f32",
          imageCount: "f32",
          imageAtlasCoordsTextureSize: "f32",
          transitionProgress: "f32",
          animateColors: "f32",
          animateSizes: "f32",
          pointsNumber: "f32",
          pointDepthFade: "f32",
          depthFadeNear: "f32",
          depthFadeFar: "f32",
          animatePositions: "f32",
          pointDefaultColor: "vec4<f32>",
          pointDefaultSize: "f32",
          strokeContrast: "f32",
          strokeDefaultShade: "f32",
          strokeDefaultWidth: "f32",
          strokeDefaultColor: "vec4<f32>",
          animateStrokeColors: "f32",
          animateStrokeWidths: "f32",
          ringDefaultColor: "vec4<f32>",
          ringDefaultShade: "f32",
          ringContrast: "f32"
        },
        defaultUniforms: {
          // Order MUST match uniformTypes and shader declaration
          ratio: t.pixelRatio,
          transformationMatrix: (() => {
            const u = i.transform ?? [1, 0, 0, 0, 1, 0, 0, 0, 1];
            return [
              u[0],
              u[1],
              u[2],
              0,
              u[3],
              u[4],
              u[5],
              0,
              u[6],
              u[7],
              u[8],
              0,
              0,
              0,
              0,
              1
            ];
          })(),
          pointsTextureSize: i.pointsTextureSize ?? 0,
          sizeScale: t.pointSizeScale,
          spaceSize: i.adjustedSpaceSize,
          screenSize: L(i.screenSize, [0, 0]),
          greyoutColor: B(i.greyoutPointColor, [0, 0, 0, 1]),
          backgroundColor: B(i.backgroundColor, [0, 0, 0, 1]),
          scalePointsOnZoom: t.scalePointsOnZoom ? 1 : 0,
          // Convert boolean to float
          maxPointSize: i.maxPointSize,
          isDarkenGreyout: i.isDarkenGreyout ?? !1 ? 1 : 0,
          // Convert boolean to float
          skipHighlighted: 0,
          // Default to 0 (false)
          skipGreyed: 0,
          // Default to 0 (false)
          hasImages: this.imageCount > 0 ? 1 : 0,
          // Convert boolean to float
          imageCount: this.imageCount,
          imageAtlasCoordsTextureSize: this.imageAtlasCoordsTextureSize ?? 0,
          transitionProgress: 1,
          animateColors: 0,
          animateSizes: 0,
          pointsNumber: n.pointsNumber ?? 0,
          pointDepthFade: 0,
          depthFadeNear: 0,
          depthFadeFar: 1,
          animatePositions: 0,
          pointDefaultColor: B(n.defaultRgba, [0, 0, 0, 1]),
          pointDefaultSize: t.pointDefaultSize,
          ...this.getStrokeUniforms(),
          ...this.getRingUniforms(),
          animateStrokeColors: 0,
          animateStrokeWidths: 0
        }
      },
      drawFragmentUniforms: {
        uniformTypes: {
          greyoutOpacity: "f32",
          pointOpacity: "f32",
          isDarkenGreyout: "f32",
          backgroundColor: "vec4<f32>",
          outlineWidth: "f32",
          renderMode: "f32",
          pickingAlpha: "f32",
          pickingIndexOffset: "f32",
          sphereShading: "f32"
        },
        defaultUniforms: {
          // -1 is a sentinel value for the shader: when greyoutOpacity is -1, the shader skips opacity override (i.e. "not set")
          greyoutOpacity: t.pointGreyoutOpacity ?? -1,
          pointOpacity: t.pointOpacity,
          isDarkenGreyout: i.isDarkenGreyout ?? !1 ? 1 : 0,
          // Convert boolean to float
          backgroundColor: B(i.backgroundColor, [0, 0, 0, 1]),
          outlineWidth: 0.9,
          renderMode: 0,
          pickingAlpha: 1,
          pickingIndexOffset: 0,
          sphereShading: 0
        }
      }
    })), this.drawCommand || (this.drawCommand = new D(e, {
      fs: vt,
      vs: xt,
      modules: [gt, Le, Pe, Se, Pt],
      topology: "point-list",
      vertexCount: n.pointsNumber ?? 0,
      indexBuffer: this.pointRenderOrderBuffer ?? null,
      attributes: {
        ...this.drawPointIndices && { pointIndices: this.drawPointIndices },
        ...this.sourceSizeBuffer && { sourceSize: this.sourceSizeBuffer },
        ...this.targetSizeBuffer && { targetSize: this.targetSizeBuffer },
        ...this.sourceColorBuffer && { sourceColor: this.sourceColorBuffer },
        ...this.targetColorBuffer && { targetColor: this.targetColorBuffer },
        ...this.shapeBuffer && { shape: this.shapeBuffer },
        ...this.imageIndicesBuffer && { imageIndex: this.imageIndicesBuffer },
        ...this.imageSizesBuffer && { imageSize: this.imageSizesBuffer },
        ...!i.is3D && this.renderRankBuffer && { renderRank: this.renderRankBuffer },
        ...s && this.sourceStrokeColorBuffer && { sourceStrokeColor: this.sourceStrokeColorBuffer },
        ...s && this.targetStrokeColorBuffer && { targetStrokeColor: this.targetStrokeColorBuffer },
        ...s && this.sourceStrokeWidthBuffer && { sourceStrokeWidth: this.sourceStrokeWidthBuffer },
        ...s && this.targetStrokeWidthBuffer && { targetStrokeWidth: this.targetStrokeWidthBuffer },
        ...o && this.ringColorBuffer && { pointRingColor: this.ringColorBuffer }
      },
      bufferLayout: [
        { name: "pointIndices", format: "float32x2" },
        { name: "sourceSize", format: "float32" },
        { name: "targetSize", format: "float32" },
        { name: "sourceColor", format: "float32x4" },
        { name: "targetColor", format: "float32x4" },
        { name: "shape", format: "float32" },
        { name: "imageIndex", format: "float32" },
        { name: "imageSize", format: "float32" },
        ...i.is3D ? [] : [{ name: "renderRank", format: "float32" }],
        ...o ? [{ name: "pointRingColor", format: "float32x4" }] : [],
        ...s ? [
          { name: "sourceStrokeColor", format: "float32x4" },
          { name: "targetStrokeColor", format: "float32x4" },
          { name: "sourceStrokeWidth", format: "float32" },
          { name: "targetStrokeWidth", format: "float32" }
        ] : []
      ],
      // luma types `defines` as Record<string, boolean>, but its runtime injects each
      // entry verbatim as `#define KEY value` — which is how the shared exit defaults
      // (variables.ts) reach the shader.
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...s ? { USE_POINT_STROKES: !0 } : {},
        ...o ? { POINT_RING_COLORS: !0 } : {},
        ...i.is3D ? { SPACE_3D: !0 } : {},
        // Shared with the CPU resolvers (GraphData.getResolvedPoint*) — the shader
        // resolves NaN channels toward these along the exit ramp.
        EXIT_DEFAULT_SIZE: G(Ve),
        EXIT_DEFAULT_COLOR_CHANNEL: G(Ae),
        EDGE_RAMP_PX: G(Ie),
        POINT_RING_SCALE: G(Be)
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        drawVertexUniforms: this.drawUniformStore.getManagedUniformBuffer("drawVertexUniforms"),
        drawFragmentUniforms: this.drawUniformStore.getManagedUniformBuffer("drawFragmentUniforms")
        // All texture bindings will be set dynamically in draw() method
      },
      parameters: i.is3D ? kt : Me
    })), i.is3D || this.drawCoreCommand || (this.drawCoreCommand = new D(e, {
      fs: vt,
      vs: xt,
      modules: [gt, Le, Pe, Se, Pt],
      topology: "point-list",
      vertexCount: n.pointsNumber ?? 0,
      indexBuffer: this.reversedPointIndexBuffer ?? null,
      attributes: {
        ...this.drawPointIndices && { pointIndices: this.drawPointIndices },
        ...this.sourceSizeBuffer && { sourceSize: this.sourceSizeBuffer },
        ...this.targetSizeBuffer && { targetSize: this.targetSizeBuffer },
        ...this.sourceColorBuffer && { sourceColor: this.sourceColorBuffer },
        ...this.targetColorBuffer && { targetColor: this.targetColorBuffer },
        ...this.shapeBuffer && { shape: this.shapeBuffer },
        ...this.imageIndicesBuffer && { imageIndex: this.imageIndicesBuffer },
        ...this.imageSizesBuffer && { imageSize: this.imageSizesBuffer },
        ...this.renderRankBuffer && { renderRank: this.renderRankBuffer },
        ...s && this.sourceStrokeColorBuffer && { sourceStrokeColor: this.sourceStrokeColorBuffer },
        ...s && this.targetStrokeColorBuffer && { targetStrokeColor: this.targetStrokeColorBuffer },
        ...s && this.sourceStrokeWidthBuffer && { sourceStrokeWidth: this.sourceStrokeWidthBuffer },
        ...s && this.targetStrokeWidthBuffer && { targetStrokeWidth: this.targetStrokeWidthBuffer },
        ...o && this.ringColorBuffer && { pointRingColor: this.ringColorBuffer }
      },
      bufferLayout: [
        { name: "pointIndices", format: "float32x2" },
        { name: "sourceSize", format: "float32" },
        { name: "targetSize", format: "float32" },
        { name: "sourceColor", format: "float32x4" },
        { name: "targetColor", format: "float32x4" },
        { name: "shape", format: "float32" },
        { name: "imageIndex", format: "float32" },
        { name: "imageSize", format: "float32" },
        { name: "renderRank", format: "float32" },
        ...o ? [{ name: "pointRingColor", format: "float32x4" }] : [],
        ...s ? [
          { name: "sourceStrokeColor", format: "float32x4" },
          { name: "targetStrokeColor", format: "float32x4" },
          { name: "sourceStrokeWidth", format: "float32" },
          { name: "targetStrokeWidth", format: "float32" }
        ] : []
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...s ? { USE_POINT_STROKES: !0 } : {},
        ...o ? { POINT_RING_COLORS: !0 } : {},
        // Must stay identical to drawCommand's defines — the two passes share one
        // cached GL program, and draw-points.vert would not compile without these.
        EXIT_DEFAULT_SIZE: G(Ve),
        EXIT_DEFAULT_COLOR_CHANNEL: G(Ae),
        EDGE_RAMP_PX: G(Ie),
        POINT_RING_SCALE: G(Be)
      },
      bindings: {
        drawVertexUniforms: this.drawUniformStore.getManagedUniformBuffer("drawVertexUniforms"),
        drawFragmentUniforms: this.drawUniformStore.getManagedUniformBuffer("drawFragmentUniforms")
        // All texture bindings will be set dynamically in draw() method
      },
      parameters: Kn
    })), this.findPointsInRectVertexCoordBuffer || (this.findPointsInRectVertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.findPointsInRectUniformStore || (this.findPointsInRectUniformStore = new z(e, {
      findPointsInRectUniforms: {
        uniformTypes: {
          // Order MUST match shader declaration order (std140 layout)
          sizeScale: "f32",
          spaceSize: "f32",
          screenSize: "vec2<f32>",
          ratio: "f32",
          transformationMatrix: "mat4x4<f32>",
          rect0: "vec2<f32>",
          rect1: "vec2<f32>",
          scalePointsOnZoom: "f32",
          maxPointSize: "f32"
        },
        defaultUniforms: {
          sizeScale: t.pointSizeScale,
          spaceSize: i.adjustedSpaceSize,
          screenSize: L(i.screenSize, [0, 0]),
          ratio: t.pixelRatio,
          transformationMatrix: i.transformationMatrix4x4,
          rect0: L((c = i.searchArea) == null ? void 0 : c[0], [0, 0]),
          rect1: L((d = i.searchArea) == null ? void 0 : d[1], [0, 0]),
          scalePointsOnZoom: t.scalePointsOnZoom ? 1 : 0,
          maxPointSize: i.maxPointSize
        }
      }
    })), this.findPointsInRectCommand || (this.findPointsInRectCommand = new D(e, {
      fs: Bn,
      vs: U,
      modules: [Se],
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.findPointsInRectVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        findPointsInRectUniforms: this.findPointsInRectUniformStore.getManagedUniformBuffer("findPointsInRectUniforms")
        // All texture bindings will be set dynamically in findPointsInRect() method
      },
      parameters: T
    })), this.findPointsInPolygonVertexCoordBuffer || (this.findPointsInPolygonVertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.findPointsInPolygonUniformStore || (this.findPointsInPolygonUniformStore = new z(e, {
      findPointsInPolygonUniforms: {
        uniformTypes: {
          // Order MUST match shader declaration order (std140 layout)
          spaceSize: "f32",
          screenSize: "vec2<f32>",
          transformationMatrix: "mat4x4<f32>",
          polygonPathLength: "f32"
        },
        defaultUniforms: {
          spaceSize: i.adjustedSpaceSize,
          screenSize: L(i.screenSize, [0, 0]),
          transformationMatrix: i.transformationMatrix4x4,
          polygonPathLength: this.polygonPathLength
        }
      }
    })), this.findPointsInPolygonCommand || (this.findPointsInPolygonCommand = new D(e, {
      fs: Un,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.findPointsInPolygonVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        findPointsInPolygonUniforms: this.findPointsInPolygonUniformStore.getManagedUniformBuffer("findPointsInPolygonUniforms")
        // All texture bindings will be set dynamically in findPointsInPolygon() method
      },
      parameters: T
    })), this.fillPickingBufferUniformStore || (this.fillPickingBufferUniformStore = new z(e, {
      fillPickingBufferUniforms: {
        uniformTypes: {
          // Order MUST match shader declaration order (std140 layout)
          pointsTextureSize: "f32",
          sizeScale: "f32",
          spaceSize: "f32",
          screenSize: "vec2<f32>",
          ratio: "f32",
          pickingPixelRatio: "f32",
          transformationMatrix: "mat4x4<f32>",
          scalePointsOnZoom: "f32",
          maxPointSize: "f32",
          skipHighlighted: "f32",
          skipGreyed: "f32",
          pointDefaultSize: "f32"
        },
        defaultUniforms: {
          pointsTextureSize: i.pointsTextureSize ?? 0,
          sizeScale: t.pointSizeScale,
          spaceSize: i.adjustedSpaceSize,
          screenSize: L(i.screenSize, [0, 0]),
          ratio: t.pixelRatio,
          pickingPixelRatio: Ne,
          transformationMatrix: i.transformationMatrix4x4,
          scalePointsOnZoom: t.scalePointsOnZoom ? 1 : 0,
          maxPointSize: i.maxPointSize,
          skipHighlighted: 0,
          skipGreyed: 0,
          pointDefaultSize: t.pointDefaultSize
        }
      }
    })), this.fillPickingBufferCommand || (this.fillPickingBufferCommand = new D(e, {
      fs: Mn,
      vs: En,
      modules: [Pe, Se],
      topology: "point-list",
      vertexCount: n.pointsNumber ?? 0,
      indexBuffer: this.pointRenderOrderBuffer ?? null,
      attributes: {
        ...this.hoveredPointIndices && { pointIndices: this.hoveredPointIndices },
        ...this.targetSizeBuffer && { size: this.targetSizeBuffer },
        ...this.imageSizesBuffer && { imageSize: this.imageSizesBuffer }
      },
      bufferLayout: [
        { name: "pointIndices", format: "float32x2" },
        { name: "size", format: "float32" },
        { name: "imageSize", format: "float32" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...i.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        fillPickingBufferUniforms: this.fillPickingBufferUniformStore.getManagedUniformBuffer("fillPickingBufferUniforms")
        // All texture bindings will be set dynamically in updatePickingBuffer() method
      },
      parameters: {
        ...T,
        // In 3D candidates depth-test against each other so the nearest point wins.
        depthWriteEnabled: i.is3D,
        depthCompare: i.is3D ? "less-equal" : "always",
        blend: !1
        // Disable blending - we want to overwrite, not blend
      }
    })), this.fillSampledPointsUniformStore || (this.fillSampledPointsUniformStore = new z(e, {
      fillSampledPointsUniforms: {
        uniformTypes: {
          // Order MUST match shader declaration order (std140 layout)
          pointsTextureSize: "f32",
          transformationMatrix: "mat4x4<f32>",
          spaceSize: "f32",
          screenSize: "vec2<f32>"
        },
        defaultUniforms: {
          pointsTextureSize: i.pointsTextureSize ?? 0,
          transformationMatrix: i.transformationMatrix4x4,
          spaceSize: i.adjustedSpaceSize,
          screenSize: L(i.screenSize, [0, 0])
        }
      }
    })), this.fillSampledPointsFboCommand || (this.fillSampledPointsFboCommand = new D(e, {
      fs: On,
      vs: Vn,
      topology: "point-list",
      vertexCount: n.pointsNumber ?? 0,
      indexBuffer: this.pointRenderOrderBuffer ?? null,
      attributes: {
        ...this.sampledPointIndices && { pointIndices: this.sampledPointIndices }
      },
      bufferLayout: [
        { name: "pointIndices", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...i.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        fillSampledPointsUniforms: this.fillSampledPointsUniformStore.getManagedUniformBuffer("fillSampledPointsUniforms")
        // All texture bindings will be set dynamically in getSampledPointPositionsMap() and getSampledPoints() methods
      },
      parameters: {
        ...T,
        depthWriteEnabled: !1,
        depthCompare: "always"
      }
    })), this.drawHighlightedVertexCoordBuffer || (this.drawHighlightedVertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.drawHighlightedUniformStore || (this.drawHighlightedUniformStore = new z(e, {
      drawHighlightedUniforms: {
        uniformTypes: {
          // Order MUST match shader declaration order (std140 layout)
          // Vertex shader uniforms:
          size: "f32",
          transformationMatrix: "mat4x4<f32>",
          pointsTextureSize: "f32",
          sizeScale: "f32",
          spaceSize: "f32",
          screenSize: "vec2<f32>",
          scalePointsOnZoom: "f32",
          pointIndex: "f32",
          maxPointSize: "f32",
          color: "vec4<f32>",
          universalPointOpacity: "f32",
          greyoutOpacity: "f32",
          isDarkenGreyout: "f32",
          backgroundColor: "vec4<f32>",
          greyoutColor: "vec4<f32>",
          // Fragment shader uniforms (width is in same block):
          width: "f32",
          pixelRatio: "f32"
        },
        defaultUniforms: {
          size: 1,
          transformationMatrix: i.transformationMatrix4x4,
          pointsTextureSize: i.pointsTextureSize ?? 0,
          sizeScale: t.pointSizeScale,
          spaceSize: i.adjustedSpaceSize,
          screenSize: L(i.screenSize, [0, 0]),
          scalePointsOnZoom: t.scalePointsOnZoom ? 1 : 0,
          pointIndex: -1,
          maxPointSize: i.maxPointSize,
          color: [0, 0, 0, 1],
          universalPointOpacity: t.pointOpacity,
          // -1 is a sentinel value for the shader: when greyoutOpacity is -1, the shader skips opacity override (i.e. "not set")
          greyoutOpacity: t.pointGreyoutOpacity ?? -1,
          isDarkenGreyout: i.isDarkenGreyout ?? !1 ? 1 : 0,
          backgroundColor: B(i.backgroundColor, [0, 0, 0, 1]),
          greyoutColor: B(i.greyoutPointColor, [0, 0, 0, 1]),
          width: 0.85,
          pixelRatio: t.pixelRatio
        }
      }
    })), this.drawHighlightedCommand || (this.drawHighlightedCommand = new D(e, {
      fs: _n,
      vs: Nn,
      modules: [Pe, Se],
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.drawHighlightedVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...i.is3D ? { SPACE_3D: !0 } : {},
        EDGE_RAMP_PX: G(Ie),
        POINT_RING_SCALE: G(Be)
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        drawHighlightedUniforms: this.drawHighlightedUniformStore.getManagedUniformBuffer("drawHighlightedUniforms")
        // All texture bindings will be set dynamically in draw() method
      },
      parameters: {
        ...T,
        blend: !0,
        blendColorOperation: "add",
        blendColorSrcFactor: "src-alpha",
        blendColorDstFactor: "one-minus-src-alpha",
        blendAlphaOperation: "add",
        blendAlphaSrcFactor: "one",
        blendAlphaDstFactor: "one-minus-src-alpha",
        // Rings draw last in 3D: depth-tested against points but never writing depth.
        depthWriteEnabled: !1,
        depthCompare: i.is3D ? "less-equal" : "always"
      }
    })), this.trackPointsVertexCoordBuffer || (this.trackPointsVertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.trackPointsCommand || (this.trackPointsCommand = new D(e, {
      fs: Hn,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.trackPointsVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0
      },
      bindings: {
        // All texture bindings will be set dynamically in trackPoints() method
      },
      parameters: T
    }));
  }
  updateColor() {
    const { device: e, store: { pointsTextureSize: t }, data: i } = this;
    if (!t) return;
    const n = i.pointColors, { source: s, target: o, previous: r } = de(
      this.device,
      n,
      this.sourceColorBuffer,
      this.targetColorBuffer,
      this.previousColorData,
      4
    );
    this.sourceColorBuffer = s, this.targetColorBuffer = o, this.previousColorData = r;
    const a = {
      ...this.sourceColorBuffer && { sourceColor: this.sourceColorBuffer },
      ...this.targetColorBuffer && { targetColor: this.targetColorBuffer }
    };
    if (this.drawCommand && this.drawCommand.setAttributes(a), this.drawCoreCommand && this.drawCoreCommand.setAttributes(a), this.config.linkColorInterpolateFromEndpoints) {
      const l = new Float32Array(t * t * 4);
      l.set(n.subarray(0, Math.min(n.length, l.length))), (!this.pointColorsTexture || this.pointColorsTexture.width !== t || this.pointColorsTexture.height !== t) && (this.pointColorsTexture && !this.pointColorsTexture.destroyed && this.pointColorsTexture.destroy(), this.pointColorsTexture = e.createTexture({
        width: t,
        height: t,
        format: "rgba32float"
      })), this.pointColorsTexture.copyImageData({
        data: l,
        bytesPerRow: C("rgba32float", t),
        mipLevel: 0,
        x: 0,
        y: 0
      });
    } else this.pointColorsTexture && (this.pointColorsTexture.destroyed || this.pointColorsTexture.destroy(), this.pointColorsTexture = void 0);
  }
  /**
   * Rebuilds the exit texture: `R` = previous absence, `G` = current absence
   * (`1` = absent). Shaders read `G` to ignore removed points, and blend `R`→`G`
   * over a position transition to animate the enter/exit fade.
   * The texture is `rgba32float` and only R/G carry meaning. `rg32float` would be
   * the natural fit, but sampling a two-channel float texture does not reliably
   * return `0` in `G` here — real points then read as absent and drop out of the
   * force aggregation, collapsing the layout. Every other sampled texture in this
   * module is `rgba32float`; matching that is what makes the guard correctly inert.
   */
  updateExit() {
    const { device: e, store: { pointsTextureSize: t }, data: i } = this;
    if (!t) return;
    const n = i.pointsNumber ?? 0, s = this.previousExitData, o = this.hasAnyAbsentPoint, r = new Float32Array(n);
    let a = !1;
    for (let d = 0; d < n; d++) {
      const u = i.pointPositions && ie(i.pointPositions, d, i.pointDimensions) ? 1 : 0;
      r[d] = u, u && (a = !0);
    }
    if (this.previousExitData = r, this.hasAnyAbsentPoint = a, !a && !o) {
      if (this.exitTexture && !this.exitTexture.destroyed && this.exitTexture.width === 1) return;
      this.exitTexture && !this.exitTexture.destroyed && this.exitTexture.destroy(), this.exitTexture = e.createTexture({ width: 1, height: 1, format: "rgba32float" }), this.exitTexture.copyImageData({
        data: new Float32Array(4),
        bytesPerRow: C("rgba32float", 1),
        mipLevel: 0,
        x: 0,
        y: 0
      });
      return;
    }
    const l = new Float32Array(t * t * 4);
    for (let d = 0; d < n; d++) {
      const u = r[d], f = d < ((s == null ? void 0 : s.length) ?? 0) ? s[d] : u;
      l[d * 4] = f, l[d * 4 + 1] = u;
    }
    const c = !!this.exitTexture && this.exitTexture.width === t && this.exitTexture.height === t;
    (!this.exitTexture || !c) && (this.exitTexture && !this.exitTexture.destroyed && this.exitTexture.destroy(), this.exitTexture = e.createTexture({
      width: t,
      height: t,
      format: "rgba32float"
    })), this.exitTexture.copyImageData({
      data: l,
      bytesPerRow: C("rgba32float", t),
      mipLevel: 0,
      x: 0,
      y: 0
    });
  }
  getPointStatusState(e) {
    const t = e * e * 4;
    return (!this._pointStatusState || this._pointStatusState.length !== t) && (this._pointStatusState = new Float32Array(t)), this._pointStatusState;
  }
  updatePointStatus() {
    const { device: e, config: t, data: i, store: { pointsTextureSize: n } } = this;
    if (!n || i.pointsNumber === void 0) return;
    this.isPickingBufferStale = !0, this.store.setHighlightedPointSet(t.highlightedPointIndices, i.pointsNumber), this.store.setOutlinedPointSet(t.outlinedPointIndices, i.pointsNumber);
    const { highlightedPointSet: s, outlinedPointSet: o } = this.store, r = t.highlightedPointIndices !== void 0, a = t.outlinedPointIndices !== void 0, l = this.getPointStatusState(n);
    for (let d = 0; d < i.pointsNumber; d++) {
      const u = d * 4;
      l[u] = r && !(s != null && s.has(d)) ? 1 : 0, l[u + 1] = a && (o != null && o.has(d)) ? 1 : 0;
    }
    const c = {
      data: l,
      bytesPerRow: C("rgba32float", n),
      mipLevel: 0,
      x: 0,
      y: 0
    };
    !this.pointStatusTexture || this.pointStatusTexture.width !== n || this.pointStatusTexture.height !== n ? (this.pointStatusTexture && !this.pointStatusTexture.destroyed && this.pointStatusTexture.destroy(), this.pointStatusTexture = e.createTexture({
      width: n,
      height: n,
      format: "rgba32float"
    }), this.pointStatusTexture.copyImageData(c)) : this.pointStatusTexture.copyImageData(c);
  }
  updatePinnedStatus() {
    const { device: e, store: { pointsTextureSize: t }, data: i } = this;
    if (!t) return;
    const n = new Float32Array(t * t * 4).fill(0);
    if (i.inputPinnedPoints && i.pointsNumber !== void 0)
      for (const s of i.inputPinnedPoints)
        s >= 0 && s < i.pointsNumber && (n[s * 4] = 1);
    !this.pinnedStatusTexture || this.pinnedStatusTexture.width !== t || this.pinnedStatusTexture.height !== t ? (this.pinnedStatusTexture && !this.pinnedStatusTexture.destroyed && this.pinnedStatusTexture.destroy(), this.pinnedStatusTexture = e.createTexture({
      width: t,
      height: t,
      format: "rgba32float"
    }), this.pinnedStatusTexture.copyImageData({
      data: n,
      bytesPerRow: C("rgba32float", t),
      mipLevel: 0,
      x: 0,
      y: 0
    })) : this.pinnedStatusTexture.copyImageData({
      data: n,
      bytesPerRow: C("rgba32float", t),
      mipLevel: 0,
      x: 0,
      y: 0
    });
  }
  updateSize() {
    var d;
    const { device: e, store: { pointsTextureSize: t }, data: i } = this;
    if (!t || i.pointsNumber === void 0) return;
    this.isPickingBufferStale = !0;
    const n = i.pointSizes, { source: s, target: o, previous: r, sourceData: a } = de(
      this.device,
      n,
      this.sourceSizeBuffer,
      this.targetSizeBuffer,
      this.previousSizeData,
      1
    );
    this.sourceSizeBuffer = s, this.targetSizeBuffer = o, this.previousSizeData = r, this.sourceSizeData = a;
    const l = {
      ...this.sourceSizeBuffer && { sourceSize: this.sourceSizeBuffer },
      ...this.targetSizeBuffer && { targetSize: this.targetSizeBuffer }
    };
    this.drawCommand && this.drawCommand.setAttributes(l), this.drawCoreCommand && this.drawCoreCommand.setAttributes(l);
    const c = new Float32Array(t * t * 4);
    for (let u = 0; u < i.pointsNumber; u++) {
      const f = i.getResolvedPointSize(u), p = ((d = i.pointImageSizes) == null ? void 0 : d[u]) ?? f;
      c[u * 4] = Math.max(f, p);
    }
    if (!this.sizeTexture || this.sizeTexture.width !== t || this.sizeTexture.height !== t) {
      this.sizeTexture && !this.sizeTexture.destroyed && this.sizeTexture.destroy();
      const u = e.createTexture({
        width: t,
        height: t,
        format: "rgba32float"
      });
      this.sizeTexture = u, u.copyImageData({
        data: c,
        bytesPerRow: C("rgba32float", t),
        mipLevel: 0,
        x: 0,
        y: 0
      });
    } else
      this.sizeTexture.copyImageData({
        data: c,
        bytesPerRow: C("rgba32float", t),
        mipLevel: 0,
        x: 0,
        y: 0
      });
  }
  updateRingColor() {
    var n, s, o, r;
    const e = this.data.pointsNumber, t = this.data.inputPointRingColors;
    if (!e || (t == null ? void 0 : t.length) !== e * 4) {
      (n = this.ringColorBuffer) == null || n.destroy(), this.ringColorBuffer = void 0;
      return;
    }
    if (!this.ringColorBuffer || this.ringColorBuffer.destroyed || this.ringColorBuffer.byteLength !== t.byteLength ? ((s = this.ringColorBuffer) == null || s.destroy(), this.ringColorBuffer = this.device.createBuffer({ data: t, usage: P.VERTEX | P.COPY_DST })) : this.ringColorBuffer.write(t), !this.programsHaveRingColors) return;
    const i = { pointRingColor: this.ringColorBuffer };
    (o = this.drawCommand) == null || o.setAttributes(i), (r = this.drawCoreCommand) == null || r.setAttributes(i);
  }
  updateStrokeColor() {
    var a, l;
    const { store: { pointsTextureSize: e }, data: t } = this;
    if (!e || !this.hasStrokes() && !this.programsHaveStrokes) return;
    const i = t.pointStrokeColors, { source: n, target: s, previous: o } = de(
      this.device,
      i,
      this.sourceStrokeColorBuffer,
      this.targetStrokeColorBuffer,
      this.previousStrokeColorData,
      4
    );
    if (this.sourceStrokeColorBuffer = n, this.targetStrokeColorBuffer = s, this.previousStrokeColorData = o, !this.programsHaveStrokes) return;
    const r = {
      ...this.sourceStrokeColorBuffer && { sourceStrokeColor: this.sourceStrokeColorBuffer },
      ...this.targetStrokeColorBuffer && { targetStrokeColor: this.targetStrokeColorBuffer }
    };
    (a = this.drawCommand) == null || a.setAttributes(r), (l = this.drawCoreCommand) == null || l.setAttributes(r);
  }
  updateStrokeWidth() {
    var l, c;
    const { store: { pointsTextureSize: e }, data: t } = this;
    if (!e) return;
    const i = t.pointStrokeWidths, n = this.previousStrokeWidthData;
    this.areStrokeWidthsResolved = !0, this.sourceStrokeWidthIsPositive = !1, this.sourceStrokeWidthUsesDefault = !1, this.targetStrokeWidthIsPositive = !1, this.targetStrokeWidthUsesDefault = !1;
    for (let d = 0; d < i.length; d++)
      this.sourceStrokeWidthIsPositive || (this.sourceStrokeWidthIsPositive = ((n == null ? void 0 : n[d]) ?? i[d]) > 0), this.sourceStrokeWidthUsesDefault || (this.sourceStrokeWidthUsesDefault = Number.isNaN((n == null ? void 0 : n[d]) ?? i[d])), this.targetStrokeWidthIsPositive || (this.targetStrokeWidthIsPositive = i[d] > 0), this.targetStrokeWidthUsesDefault || (this.targetStrokeWidthUsesDefault = Number.isNaN(i[d]));
    if (!this.hasStrokes() && !this.programsHaveStrokes) return;
    const { source: s, target: o, previous: r } = de(
      this.device,
      i,
      this.sourceStrokeWidthBuffer,
      this.targetStrokeWidthBuffer,
      n,
      1
    );
    if (this.sourceStrokeWidthBuffer = s, this.targetStrokeWidthBuffer = o, this.previousStrokeWidthData = r, !this.programsHaveStrokes) return;
    const a = {
      ...this.sourceStrokeWidthBuffer && { sourceStrokeWidth: this.sourceStrokeWidthBuffer },
      ...this.targetStrokeWidthBuffer && { targetStrokeWidth: this.targetStrokeWidthBuffer }
    };
    (l = this.drawCommand) == null || l.setAttributes(a), (c = this.drawCoreCommand) == null || c.setAttributes(a);
  }
  updateShape() {
    const { device: e, data: t } = this;
    if (t.pointsNumber === void 0 || t.pointShapes === void 0) return;
    const i = t.pointShapes, n = i.byteLength;
    !this.shapeBuffer || this.shapeBuffer.byteLength !== n ? (this.shapeBuffer && !this.shapeBuffer.destroyed && this.shapeBuffer.destroy(), this.shapeBuffer = e.createBuffer({
      data: i,
      usage: P.VERTEX | P.COPY_DST
    })) : this.shapeBuffer.write(i), this.drawCommand && this.drawCommand.setAttributes({
      shape: this.shapeBuffer
    }), this.drawCoreCommand && this.drawCoreCommand.setAttributes({
      shape: this.shapeBuffer
    });
  }
  updateImageIndices() {
    const { device: e, data: t } = this;
    if (t.pointsNumber === void 0 || t.pointImageIndices === void 0) return;
    const i = t.pointImageIndices, n = i.byteLength;
    !this.imageIndicesBuffer || this.imageIndicesBuffer.byteLength !== n ? (this.imageIndicesBuffer && !this.imageIndicesBuffer.destroyed && this.imageIndicesBuffer.destroy(), this.imageIndicesBuffer = e.createBuffer({
      data: i,
      usage: P.VERTEX | P.COPY_DST
    })) : this.imageIndicesBuffer.write(i), this.drawCommand && this.drawCommand.setAttributes({
      imageIndex: this.imageIndicesBuffer
    }), this.drawCoreCommand && this.drawCoreCommand.setAttributes({
      imageIndex: this.imageIndicesBuffer
    });
  }
  updateImageSizes() {
    const { device: e, data: t } = this;
    if (t.pointsNumber === void 0 || t.pointImageSizes === void 0) return;
    const i = t.pointImageSizes, n = i.byteLength;
    !this.imageSizesBuffer || this.imageSizesBuffer.byteLength !== n ? (this.imageSizesBuffer && !this.imageSizesBuffer.destroyed && this.imageSizesBuffer.destroy(), this.imageSizesBuffer = e.createBuffer({
      data: i,
      usage: P.VERTEX | P.COPY_DST
    })) : this.imageSizesBuffer.write(i), this.drawCommand && this.drawCommand.setAttributes({
      imageSize: this.imageSizesBuffer
    }), this.drawCoreCommand && this.drawCoreCommand.setAttributes({
      imageSize: this.imageSizesBuffer
    }), this.fillPickingBufferCommand && this.fillPickingBufferCommand.setAttributes({
      imageSize: this.imageSizesBuffer
    }), this.isPickingBufferStale = !0;
  }
  createAtlas() {
    var l;
    const { device: e, data: t, store: i } = this;
    if (!((l = t.inputImageData) != null && l.length)) {
      this.imageCount = 0, this.imageAtlasCoordsTextureSize = 0, this.imageAtlasCoordsTexture || (this.imageAtlasCoordsTexture = e.createTexture({
        data: new Float32Array(4).fill(0),
        width: 1,
        height: 1,
        format: "rgba32float"
      })), this.imageAtlasTexture || (this.imageAtlasTexture = e.createTexture({
        data: new Uint8Array(4).fill(0),
        width: 1,
        height: 1,
        format: "rgba8unorm"
      }));
      return;
    }
    const n = Xn(t.inputImageData, i.webglMaxTextureSize);
    if (!n) {
      console.warn("Failed to create atlas from image data");
      return;
    }
    this.imageCount = t.inputImageData.length;
    const { atlasData: s, atlasSize: o, atlasCoords: r, atlasCoordsSize: a } = n;
    this.imageAtlasCoordsTextureSize = a, this.imageAtlasTexture && !this.imageAtlasTexture.destroyed && this.imageAtlasTexture.destroy(), this.imageAtlasTexture = e.createTexture({
      width: o,
      height: o,
      format: "rgba8unorm"
    }), this.imageAtlasTexture.copyImageData({
      data: s,
      bytesPerRow: C("rgba8unorm", o),
      rowsPerImage: o,
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.imageAtlasCoordsTexture && !this.imageAtlasCoordsTexture.destroyed && this.imageAtlasCoordsTexture.destroy(), this.imageAtlasCoordsTexture = e.createTexture({
      width: a,
      height: a,
      format: "rgba32float"
    }), this.imageAtlasCoordsTexture.copyImageData({
      data: r,
      bytesPerRow: C("rgba32float", a),
      rowsPerImage: a,
      mipLevel: 0,
      x: 0,
      y: 0
    });
  }
  updateSampledPointsGrid() {
    const { store: { screenSize: e }, config: { pointSamplingDistance: t }, device: i } = this;
    let n = t ?? Math.min(...e) / 2;
    n === 0 && (n = E.pointSamplingDistance);
    const s = Math.ceil(e[0] / n), o = Math.ceil(e[1] / n);
    s === 0 || o === 0 || (!this.sampledPointsFbo || this.sampledPointsFbo.width !== s || this.sampledPointsFbo.height !== o) && (this.sampledPointsFbo && !this.sampledPointsFbo.destroyed && this.sampledPointsFbo.destroy(), this.sampledPointsFbo = i.createFramebuffer({
      width: s,
      height: o,
      colorAttachments: ["rgba32float"]
    }));
  }
  /**
   * Refresh `trackedPositionsFbo` from `currentPositionTexture` (one GPU draw,
   * no CPU sync). Must run after every write to `currentPositionTexture`:
   * - `updatePosition()` — simulation tick
   * - `drag()` — pointer drag
   * - `interpolatePosition()` — each frame of a position transition
   * - `writePositionTexture()` — CPU upload from `updatePositions` (`setPointPositions`,
   *   non-animated path; or animated path when the texture had to be recreated)
   *
   * `trackPointsByIndices()` self-calls after reallocating; no manual follow-up needed.
   */
  addTracker(e) {
    e.attach(this) && this.trackers.add(e);
  }
  removeTracker(e) {
    this.trackers.delete(e);
  }
  gatherTrackedPositions(e, t) {
    const i = () => {
      if (!this.trackPointsCommand || !this.currentPositionTexture || this.currentPositionTexture.destroyed) return !1;
      this.trackPointsCommand.setBindings({ positionsTexture: this.currentPositionTexture, trackedIndices: e });
      const n = this.device.beginRenderPass({ framebuffer: t });
      return this.trackPointsCommand.draw(n), n.end(), !0;
    };
    return this.withHostState ? this.withHostState(i) : i();
  }
  trackPoints() {
    for (const e of this.trackers) e.gather();
    this.withHostState ? this.withHostState(() => this.gatherTrackedPoints()) : this.gatherTrackedPoints();
  }
  gatherTrackedPoints() {
    var t;
    if (!((t = this.trackedIndices) != null && t.length) || !this.trackPointsCommand || !this.trackedPositionsFbo || this.trackedPositionsFbo.destroyed || !this.currentPositionTexture || this.currentPositionTexture.destroyed || !this.trackedIndicesTexture || this.trackedIndicesTexture.destroyed) return;
    this.trackPointsCommand.setBindings({
      positionsTexture: this.currentPositionTexture,
      trackedIndices: this.trackedIndicesTexture
    });
    const e = this.device.beginRenderPass({
      framebuffer: this.trackedPositionsFbo
    });
    this.trackPointsCommand.draw(e), e.end();
  }
  /** A point's size as `draw-points.vert` blends it at `progress` of a size transition. */
  getAnimatedSize(e, t) {
    var o;
    const i = this.data.getResolvedPointSize(e), n = (o = this.sourceSizeData) == null ? void 0 : o[e];
    if (n === void 0) return i;
    const s = Number.isNaN(n) ? this.config.pointDefaultSize : n;
    return s + (i - s) * t;
  }
  setTransitionProgress(e, t = !1, i = !1, n = !1, s = !1, o = !1) {
    this.transitionProgress = e, this.shouldAnimatePointColors = t, this.shouldAnimatePointSizes = i, this.shouldAnimateStrokeColors = s, this.shouldAnimateStrokeWidths = o, this.shouldAnimatePointPositions = n;
  }
  drawPicking(e, t) {
    this.draw(e, { alpha: t });
  }
  draw(e, t) {
    var u, f, p, m;
    const { data: i, config: n, store: s } = this;
    if (this.targetColorBuffer || this.updateColor(), this.targetSizeBuffer || this.updateSize(), (!this.areStrokeWidthsResolved || this.hasStrokes() && !this.targetStrokeWidthBuffer) && this.updateStrokeWidth(), this.hasStrokes() && !this.targetStrokeColorBuffer && this.updateStrokeColor(), this.exitTexture || this.updateExit(), this.shapeBuffer || this.updateShape(), this.imageIndicesBuffer || this.updateImageIndices(), this.imageSizesBuffer || this.updateImageSizes(), this.renderRankBuffer || this.updateRenderOrder(), (this.programsHaveStrokes !== this.hasStrokes() || this.programsHaveRingColors !== !!this.ringColorBuffer) && this.initPrograms(), !this.drawCommand || !this.drawUniformStore || !this.currentPositionTexture || this.currentPositionTexture.destroyed || !this.pointStatusTexture || this.pointStatusTexture.destroyed || !this.exitTexture || this.exitTexture.destroyed || (!this.imageAtlasTexture || !this.imageAtlasCoordsTexture) && (this.createAtlas(), !this.imageAtlasTexture || !this.imageAtlasCoordsTexture) || this.imageAtlasTexture.destroyed || this.imageAtlasCoordsTexture.destroyed || !i.pointsNumber || i.pointsNumber === 0 || !s.screenSize || s.screenSize[0] === 0 || s.screenSize[1] === 0)
      return;
    this.drawCommand.setVertexCount(i.pointsNumber);
    const o = {
      ratio: n.pixelRatio,
      transformationMatrix: s.transformationMatrix4x4,
      pointsTextureSize: s.pointsTextureSize ?? 0,
      sizeScale: n.pointSizeScale,
      spaceSize: s.adjustedSpaceSize,
      screenSize: L(s.screenSize, [0, 0]),
      greyoutColor: B(s.greyoutPointColor, [-1, -1, -1, -1]),
      backgroundColor: B(s.backgroundColor, [0, 0, 0, 1]),
      scalePointsOnZoom: n.scalePointsOnZoom ? 1 : 0,
      // Convert boolean to float
      maxPointSize: s.maxPointSize,
      isDarkenGreyout: s.isDarkenGreyout ?? !1 ? 1 : 0,
      // Convert boolean to float
      hasImages: this.imageCount > 0 ? 1 : 0,
      // Convert boolean to float
      imageCount: this.imageCount,
      imageAtlasCoordsTextureSize: this.imageAtlasCoordsTextureSize ?? 0,
      transitionProgress: this.transitionProgress,
      animateColors: this.shouldAnimatePointColors ? 1 : 0,
      animateSizes: this.shouldAnimatePointSizes ? 1 : 0,
      pointsNumber: i.pointsNumber,
      // 3D depth cueing: fade strength and the eye-depth range of the scene
      // sphere (written by the camera each time its matrices update)
      pointDepthFade: s.is3D ? n.pointDepthFade : 0,
      depthFadeNear: s.depthFadeRange[0],
      depthFadeFar: s.depthFadeRange[1],
      // Drive the exit ramp only during a position transition (see draw-points.vert)
      animatePositions: this.shouldAnimatePointPositions ? 1 : 0,
      // Read-time NaN resolution needs the config defaults on the GPU.
      // Cached parse — draw() runs per frame, so no color-string parsing here.
      pointDefaultColor: B(i.defaultRgba, [0, 0, 0, 1]),
      pointDefaultSize: n.pointDefaultSize,
      ...this.getStrokeUniforms(),
      ...this.getRingUniforms(),
      animateStrokeColors: this.shouldAnimateStrokeColors ? 1 : 0,
      animateStrokeWidths: this.shouldAnimateStrokeWidths ? 1 : 0
    }, r = {
      // -1 is a sentinel value for the shader: when greyoutOpacity is -1, the shader skips opacity override (i.e. "not set")
      greyoutOpacity: n.pointGreyoutOpacity ?? -1,
      pointOpacity: n.pointOpacity,
      isDarkenGreyout: s.isDarkenGreyout ?? !1 ? 1 : 0,
      // Convert boolean to float
      backgroundColor: B(s.backgroundColor, [0, 0, 0, 1]),
      outlineWidth: 0.9,
      renderMode: 0,
      sphereShading: n.pointSphereShading ? 1 : 0
    }, a = {
      positionsTexture: this.currentPositionTexture,
      pointStatus: this.pointStatusTexture,
      exitTexture: this.exitTexture,
      imageAtlasTexture: this.imageAtlasTexture,
      imageAtlasCoords: this.imageAtlasCoordsTexture
    };
    if (t) {
      const g = { ...r, renderMode: 3, pickingAlpha: t.alpha, pickingIndexOffset: 0 };
      this.drawCommand.setParameters({ ...T, ...s.is3D ? { depthCompare: "less-equal", depthWriteEnabled: !0 } : {} });
      try {
        this.drawCommand.setBindings(a);
        const v = n.highlightedPointIndices !== void 0 ? [{ skipHighlighted: 1, skipGreyed: 0 }, { skipHighlighted: 0, skipGreyed: 1 }] : [{ skipHighlighted: 0, skipGreyed: 0 }];
        for (const x of v)
          this.drawUniformStore.setUniforms({
            drawVertexUniforms: { ...o, ...x },
            drawFragmentUniforms: g
          }), this.drawCommand.draw(e);
      } finally {
        this.drawCommand.setParameters(s.is3D ? kt : this.isOcclusionCullingActive ? bt : Me);
      }
      return;
    }
    const l = n.highlightedPointIndices !== void 0, c = n.pointOcclusionCulling && n.pointOpacity >= 1 && !l && !s.is3D && !!this.drawCoreCommand && ((u = this.reversedPointIndexBuffer) == null ? void 0 : u.byteLength) === i.pointsNumber * 4;
    c !== this.isOcclusionCullingActive && (this.drawCommand.setParameters(c ? bt : Me), this.isOcclusionCullingActive = c), c && this.drawCoreCommand ? (this.drawUniformStore.setUniforms({
      drawVertexUniforms: {
        ...o,
        skipHighlighted: 0,
        skipGreyed: 0
      },
      drawFragmentUniforms: {
        ...r,
        renderMode: 1
      }
    }), this.drawCoreCommand.setVertexCount(i.pointsNumber), this.drawCoreCommand.setBindings(a), this.drawCoreCommand.draw(e), this.drawUniformStore.setUniforms({
      drawFragmentUniforms: {
        ...r,
        renderMode: 2
      }
    }), this.drawCommand.setBindings(a), this.drawCommand.draw(e)) : l ? (this.drawUniformStore.setUniforms({
      drawVertexUniforms: {
        ...o,
        skipHighlighted: 1,
        skipGreyed: 0
      },
      drawFragmentUniforms: r
    }), this.drawCommand.setBindings(a), this.drawCommand.draw(e), this.drawUniformStore.setUniforms({
      drawVertexUniforms: {
        ...o,
        skipHighlighted: 0,
        skipGreyed: 1
      },
      drawFragmentUniforms: r
    }), this.drawCommand.setBindings(a), this.drawCommand.draw(e)) : (this.drawUniformStore.setUniforms({
      drawVertexUniforms: {
        ...o,
        skipHighlighted: 0,
        skipGreyed: 0
      },
      drawFragmentUniforms: r
    }), this.drawCommand.setBindings(a), this.drawCommand.draw(e));
    const d = s.hostHoveredPointIndex ?? (n.renderHoveredPointRing ? (f = s.hoveredPoint) == null ? void 0 : f.index : void 0);
    if (d !== void 0 && this.drawHighlightedCommand && this.drawHighlightedUniformStore) {
      if (!this.currentPositionTexture || this.currentPositionTexture.destroyed || !this.pointStatusTexture || this.pointStatusTexture.destroyed || !this.exitTexture || this.exitTexture.destroyed) return;
      const g = i.getResolvedPointSize(d), v = ((p = i.pointImageSizes) == null ? void 0 : p[d]) ?? g;
      this.drawHighlightedUniformStore.setUniforms({
        drawHighlightedUniforms: {
          size: Math.max(g, v),
          transformationMatrix: s.transformationMatrix4x4,
          pointsTextureSize: s.pointsTextureSize ?? 0,
          sizeScale: n.pointSizeScale,
          spaceSize: s.adjustedSpaceSize,
          screenSize: L(s.screenSize, [0, 0]),
          scalePointsOnZoom: n.scalePointsOnZoom ? 1 : 0,
          pointIndex: d,
          maxPointSize: s.maxPointSize,
          color: B(s.hoveredPointRingColor, [0, 0, 0, 1]),
          universalPointOpacity: n.pointOpacity,
          // -1 is a sentinel value for the shader: when greyoutOpacity is -1, the shader skips opacity override (i.e. "not set")
          greyoutOpacity: n.pointGreyoutOpacity ?? -1,
          isDarkenGreyout: s.isDarkenGreyout ?? !1 ? 1 : 0,
          backgroundColor: B(s.backgroundColor, [0, 0, 0, 1]),
          greyoutColor: B(s.greyoutPointColor, [0, 0, 0, 1]),
          width: 0.85,
          pixelRatio: n.pixelRatio
        }
      }), this.drawHighlightedCommand.setBindings({
        positionsTexture: this.currentPositionTexture,
        pointStatus: this.pointStatusTexture,
        exitTexture: this.exitTexture
      }), this.drawHighlightedCommand.draw(e);
    }
    if (s.focusedPoint && this.drawHighlightedCommand && this.drawHighlightedUniformStore) {
      if (!this.currentPositionTexture || this.currentPositionTexture.destroyed || !this.pointStatusTexture || this.pointStatusTexture.destroyed || !this.exitTexture || this.exitTexture.destroyed) return;
      const g = i.getResolvedPointSize(s.focusedPoint.index), v = ((m = i.pointImageSizes) == null ? void 0 : m[s.focusedPoint.index]) ?? g;
      this.drawHighlightedUniformStore.setUniforms({
        drawHighlightedUniforms: {
          size: Math.max(g, v),
          transformationMatrix: s.transformationMatrix4x4,
          pointsTextureSize: s.pointsTextureSize ?? 0,
          sizeScale: n.pointSizeScale,
          spaceSize: s.adjustedSpaceSize,
          screenSize: L(s.screenSize, [0, 0]),
          scalePointsOnZoom: n.scalePointsOnZoom ? 1 : 0,
          pointIndex: s.focusedPoint.index,
          maxPointSize: s.maxPointSize,
          color: B(s.focusedPointRingColor, [0, 0, 0, 1]),
          universalPointOpacity: n.pointOpacity,
          // -1 is a sentinel value for the shader: when greyoutOpacity is -1, the shader skips opacity override (i.e. "not set")
          greyoutOpacity: n.pointGreyoutOpacity ?? -1,
          isDarkenGreyout: s.isDarkenGreyout ?? !1 ? 1 : 0,
          backgroundColor: B(s.backgroundColor, [0, 0, 0, 1]),
          greyoutColor: B(s.greyoutPointColor, [0, 0, 0, 1]),
          width: 0.85,
          pixelRatio: n.pixelRatio
        }
      }), this.drawHighlightedCommand.setBindings({
        positionsTexture: this.currentPositionTexture,
        pointStatus: this.pointStatusTexture,
        exitTexture: this.exitTexture
      }), this.drawHighlightedCommand.draw(e);
    }
  }
  updatePosition(e = this.config.simulationFriction) {
    if (!this.updatePositionCommand || !this.updatePositionUniformStore || !this.currentPositionFbo || this.currentPositionFbo.destroyed || !this.previousPositionTexture || this.previousPositionTexture.destroyed || !this.velocityTexture || this.velocityTexture.destroyed || !this.pinnedStatusTexture || this.pinnedStatusTexture.destroyed || (this.exitTexture || this.updateExit(), !this.exitTexture || this.exitTexture.destroyed)) return;
    this.updatePositionUniformStore.setUniforms({
      updatePositionUniforms: {
        friction: Number.isFinite(e) ? e : E.simulationFriction,
        spaceSize: this.store.adjustedSpaceSize
      }
    }), this.updatePositionCommand.setBindings({
      positionsTexture: this.previousPositionTexture,
      velocity: this.velocityTexture,
      pinnedStatusTexture: this.pinnedStatusTexture,
      exitTexture: this.exitTexture
    });
    const t = this.device.beginRenderPass({
      framebuffer: this.currentPositionFbo
    });
    this.updatePositionCommand.draw(t), t.end(), this.isPositionsUpToDate = !1, this.positionVersion++;
  }
  drag() {
    var i;
    if (!this.dragPointCommand || !this.dragPointUniformStore || !this.currentPositionFbo || this.currentPositionFbo.destroyed || !this.previousPositionTexture || this.previousPositionTexture.destroyed) return;
    const e = this.store.is3D ? [...this.store.mousePosition3D, 0] : [this.store.mousePosition[0] ?? 0, this.store.mousePosition[1] ?? 0, 0, 0];
    this.dragPointUniformStore.setUniforms({
      dragPointUniforms: {
        mousePos: e,
        index: ((i = this.store.hoveredPoint) == null ? void 0 : i.index) ?? -1
      }
    }), this.dragPointCommand.setBindings({
      positionsTexture: this.previousPositionTexture
    });
    const t = this.device.beginRenderPass({
      framebuffer: this.currentPositionFbo
    });
    this.dragPointCommand.draw(t), t.end(), this.isPositionsUpToDate = !1, this.positionVersion++;
  }
  setPointPositionsByIndices(e, t, i = 2) {
    var l, c;
    const { store: { pointsTextureSize: n }, data: s } = this;
    if (!n || s.pointsNumber === void 0 || !this.currentPositionTexture || this.currentPositionTexture.destroyed) return;
    const o = [this.currentPositionTexture];
    if (((l = this.transition) == null ? void 0 : l.isActiveFor(F.Positions)) || ((c = this.transition) == null ? void 0 : c.isPendingFor(F.Positions)))
      for (const d of [this.sourcePositionTexture, this.targetPositionTexture])
        d && !d.destroyed && o.push(d);
    const a = new Float32Array(4);
    for (let d = 0, u = e.length; d < u; d += 1) {
      const f = e[d];
      if (!(!Number.isInteger(f) || f < 0 || f >= s.pointsNumber) && !s.isPointAbsent(f) && (a[0] = t[d * i], a[1] = t[d * i + 1], a[3] = i === 3 ? t[d * i + 2] : 0, !(Number.isNaN(a[0]) || Number.isNaN(a[1]) || Number.isNaN(a[3])))) {
        a[0] = ce(a[0], this.store.adjustedSpaceSize), a[1] = ce(a[1], this.store.adjustedSpaceSize), a[3] = ce(a[3], this.store.adjustedSpaceSize), a[2] = f;
        for (const p of o)
          p.copyImageData({
            data: a,
            x: f % n,
            y: Math.floor(f / n),
            width: 1,
            height: 1,
            bytesPerRow: C("rgba32float", 1),
            mipLevel: 0
          });
      }
    }
    this.positionVersion++, this.isPositionsUpToDate = !1, this.isPickingBufferStale = !0, this.areClusterCentroidsUpToDate = !1;
  }
  setPointPinnedStatus(e, t) {
    const { store: { pointsTextureSize: i }, data: n } = this;
    if (!(!i || n.pointsNumber === void 0) && !(e < 0 || e >= n.pointsNumber)) {
      if (!this.pinnedStatusTexture || this.pinnedStatusTexture.destroyed || this.pinnedStatusTexture.width !== i || this.pinnedStatusTexture.height !== i) {
        this.updatePinnedStatus();
        return;
      }
      this.pinnedStatusTexture.copyImageData({
        data: new Float32Array([t ? 1 : 0, 0, 0, 0]),
        x: e % i,
        y: Math.floor(e / i),
        width: 1,
        height: 1,
        bytesPerRow: C("rgba32float", 1),
        mipLevel: 0
      });
    }
  }
  async readPositionPixelsAsync() {
    const e = this.currentPositionFbo, t = this.data.pointsNumber, i = this.device.gl, n = e == null ? void 0 : e.handle;
    if (!i || !e || e.destroyed || !n) return;
    const { width: s, height: o } = e, r = new ae(i, s * o * 4);
    try {
      if (!r.issue(n, 0, 0, s, o)) return;
      const a = performance.now();
      for (; r.inFlight; ) {
        if (await new Promise((c) => {
          setTimeout(c, 1);
        }), e.destroyed || t !== this.data.pointsNumber || performance.now() - a >= 1e3) return;
        const l = r.poll();
        if (l) return l;
      }
      return;
    } finally {
      r.destroy();
    }
  }
  findPointsInRect() {
    var t, i;
    if (!this.findPointsInRectCommand || !this.findPointsInRectUniformStore || !this.searchFbo || this.searchFbo.destroyed || !this.currentPositionTexture || this.currentPositionTexture.destroyed || !this.sizeTexture || this.sizeTexture.destroyed || (this.exitTexture || this.updateExit(), !this.exitTexture || this.exitTexture.destroyed)) return !1;
    this.findPointsInRectUniformStore.setUniforms({
      findPointsInRectUniforms: {
        spaceSize: this.store.adjustedSpaceSize,
        screenSize: L(this.store.screenSize, [0, 0]),
        sizeScale: this.config.pointSizeScale,
        transformationMatrix: this.store.transformationMatrix4x4,
        ratio: this.config.pixelRatio,
        rect0: L((t = this.store.searchArea) == null ? void 0 : t[0], [0, 0]),
        rect1: L((i = this.store.searchArea) == null ? void 0 : i[1], [0, 0]),
        scalePointsOnZoom: this.config.scalePointsOnZoom ? 1 : 0,
        // Convert boolean to number
        maxPointSize: this.store.maxPointSize
      }
    }), this.findPointsInRectCommand.setBindings({
      positionsTexture: this.currentPositionTexture,
      pointSize: this.sizeTexture,
      exitTexture: this.exitTexture
    });
    const e = this.device.beginRenderPass({
      framebuffer: this.searchFbo
    });
    return this.findPointsInRectCommand.draw(e), e.end(), !0;
  }
  findPointsInPolygon() {
    if (!this.findPointsInPolygonCommand || !this.findPointsInPolygonUniformStore || !this.searchFbo || this.searchFbo.destroyed || !this.currentPositionTexture || this.currentPositionTexture.destroyed || !this.polygonPathTexture || this.polygonPathTexture.destroyed || (this.exitTexture || this.updateExit(), !this.exitTexture || this.exitTexture.destroyed)) return !1;
    this.findPointsInPolygonUniformStore.setUniforms({
      findPointsInPolygonUniforms: {
        spaceSize: this.store.adjustedSpaceSize,
        screenSize: L(this.store.screenSize, [0, 0]),
        transformationMatrix: this.store.transformationMatrix4x4,
        polygonPathLength: this.polygonPathLength
      }
    }), this.findPointsInPolygonCommand.setBindings({
      positionsTexture: this.currentPositionTexture,
      polygonPathTexture: this.polygonPathTexture,
      exitTexture: this.exitTexture
    });
    const e = this.device.beginRenderPass({
      framebuffer: this.searchFbo
    });
    return this.findPointsInPolygonCommand.draw(e), e.end(), !0;
  }
  updatePolygonPath(e) {
    const { device: t } = this;
    if (this.polygonPathLength = e.length, e.length === 0) {
      this.polygonPathTexture && !this.polygonPathTexture.destroyed && this.polygonPathTexture.destroy(), this.polygonPathTexture = void 0;
      return;
    }
    const i = Math.ceil(Math.sqrt(e.length)), n = new Float32Array(i * i * 4);
    for (const [s, o] of e.entries()) {
      const [r, a] = o;
      n[s * 4] = r, n[s * 4 + 1] = a, n[s * 4 + 2] = 0, n[s * 4 + 3] = 0;
    }
    !this.polygonPathTexture || this.polygonPathTexture.width !== i || this.polygonPathTexture.height !== i ? (this.polygonPathTexture && !this.polygonPathTexture.destroyed && this.polygonPathTexture.destroy(), this.polygonPathTexture = t.createTexture({
      width: i,
      height: i,
      format: "rgba32float"
    }), this.polygonPathTexture.copyImageData({
      data: n,
      bytesPerRow: C("rgba32float", i),
      mipLevel: 0,
      x: 0,
      y: 0
    })) : this.polygonPathTexture.copyImageData({
      data: n,
      bytesPerRow: C("rgba32float", i),
      mipLevel: 0,
      x: 0,
      y: 0
    });
  }
  /**
   * Re-renders the screen-space picking buffer ([index, x, y, z] per pixel).
   * Runs only when `isPickingBufferStale` — while the scene is static, hover
   * detection re-reads the existing buffer and never touches the point set.
   */
  updatePickingBuffer() {
    if (!this.isPickingBufferStale || !this.ensurePickingBuffer() || !this.pickingFbo || this.pickingFbo.destroyed || !this.fillPickingBufferCommand || !this.fillPickingBufferUniformStore || !this.currentPositionTexture || this.currentPositionTexture.destroyed || (this.pointStatusTexture || this.updatePointStatus(), !this.pointStatusTexture || this.pointStatusTexture.destroyed) || !this.exitTexture || this.exitTexture.destroyed) return;
    this.fillPickingBufferCommand.setVertexCount(this.data.pointsNumber ?? 0), this.fillPickingBufferCommand.setAttributes({
      ...this.hoveredPointIndices && { pointIndices: this.hoveredPointIndices },
      ...this.targetSizeBuffer && { size: this.targetSizeBuffer },
      ...this.imageSizesBuffer && { imageSize: this.imageSizesBuffer }
    });
    const e = L(this.store.screenSize, [0, 0]), t = {
      ratio: this.config.pixelRatio,
      sizeScale: this.config.pointSizeScale,
      pointsTextureSize: this.store.pointsTextureSize ?? 0,
      transformationMatrix: this.store.transformationMatrix4x4,
      spaceSize: this.store.adjustedSpaceSize,
      screenSize: e,
      scalePointsOnZoom: this.config.scalePointsOnZoom ? 1 : 0,
      // Sprite sizes are computed in CSS px and rasterized into the smaller buffer
      pickingPixelRatio: e[0] > 0 ? this.pickingFbo.width / e[0] : Ne,
      maxPointSize: this.store.maxPointSize,
      // A NaN size in the buffer means "use the config default" (read-time resolution)
      pointDefaultSize: this.config.pointDefaultSize
    }, i = {
      positionsTexture: this.currentPositionTexture,
      pointStatus: this.pointStatusTexture,
      exitTexture: this.exitTexture
    }, n = this.device.beginRenderPass({
      framebuffer: this.pickingFbo,
      // -1 in the index channel marks "no candidate" (validity is index >= 0)
      clearColor: [-1, 0, 0, 0],
      clearDepth: 1
    });
    this.config.highlightedPointIndices !== void 0 ? (this.fillPickingBufferUniformStore.setUniforms({
      fillPickingBufferUniforms: {
        ...t,
        skipHighlighted: 1,
        skipGreyed: 0
      }
    }), this.fillPickingBufferCommand.setBindings(i), this.fillPickingBufferCommand.draw(n), this.fillPickingBufferUniformStore.setUniforms({
      fillPickingBufferUniforms: {
        ...t,
        skipHighlighted: 0,
        skipGreyed: 1
      }
    }), this.fillPickingBufferCommand.setBindings(i), this.fillPickingBufferCommand.draw(n)) : (this.fillPickingBufferUniformStore.setUniforms({
      fillPickingBufferUniforms: {
        ...t,
        skipHighlighted: 0,
        skipGreyed: 0
      }
    }), this.fillPickingBufferCommand.setBindings(i), this.fillPickingBufferCommand.draw(n)), n.end(), this.isPickingBufferStale = !1;
  }
  /**
   * Synchronous pick at the current cursor position: refreshes the picking
   * buffer if stale and reads the cursor window with a blocking `readPixels`.
   * Reserved for interactions that need the result in the same event (clicks,
   * drag starts) — frame-loop hover uses the async path instead.
   */
  pickPointSync() {
    this.updatePickingBuffer();
    const e = this.getPickingWindow();
    if (!e || !this.pickingFbo || this.pickingFbo.destroyed) return;
    const t = N(this.device, this.pickingFbo, e.x, e.y, M, M);
    return this.resolvePickedPoint(t, e.centerX - e.x, e.centerY - e.y);
  }
  /**
   * Starts an asynchronous pick at the current cursor position. The result is
   * collected one or more frames later via `takePickResult()` — no GPU→CPU
   * stall. Returns whether the detection was actually issued (or is
   * structurally impossible, which callers should treat the same): `false`
   * only for the retryable case — the readback slot still occupied by a
   * previous pick — so the caller can keep its detection trigger armed and
   * retry instead of silently losing the hover.
   */
  requestPickPoint() {
    var n;
    if ((n = this.pickingReadback) != null && n.inFlight) return !1;
    if (this.updatePickingBuffer(), !this.pickingFbo || this.pickingFbo.destroyed) return !0;
    const e = this.device.gl, t = this.pickingFbo.handle;
    if (!e || !t) return !0;
    this.pickingReadback || (this.pickingReadback = new ae(e, M * M * 4));
    const i = this.getPickingWindow();
    return i ? this.pickingReadback.issue(t, i.x, i.y, M, M) ? (this.issuedPickingWindow = i, !0) : !1 : !0;
  }
  /**
   * Drops an in-flight async pick and its issued window. Called when the
   * pending result can no longer be trusted: a synchronous pick superseded it,
   * or the point data it was rasterized from was replaced.
   */
  discardPendingPick() {
    var e;
    (e = this.pickingReadback) == null || e.cancel(), this.issuedPickingWindow = void 0;
  }
  /**
   * Drops the pick and the tracked-positions copy in flight. The next non-blocking read asks
   * for another copy; the next hover detection issues another pick.
   */
  cancelPendingReadbacks() {
    var e;
    for (const t of this.trackers) t.cancelReadback();
    this.discardPendingPick(), (e = this.trackedPositionsReadback) == null || e.cancel();
  }
  /**
   * Collects the result of a `requestPickPoint()` once the GPU finished the
   * copy. Returns `undefined` while nothing is ready, `null` for "no point
   * under the cursor", or the picked point.
   */
  takePickResult() {
    if (!this.pickingReadback || !this.issuedPickingWindow) return;
    const e = this.pickingReadback.poll();
    if (!e) return;
    const t = this.issuedPickingWindow;
    return this.issuedPickingWindow = void 0, this.resolvePickedPoint(e, t.centerX - t.x, t.centerY - t.y) ?? null;
  }
  trackPointsByIndices(e) {
    var s;
    const { device: t } = this;
    if (this.trackedIndices = e, this.trackedPositions2D = void 0, this.trackedPositions3D = void 0, this.isPositionsUpToDate = !1, this.positionVersion++, (s = this.trackedPositionsReadback) == null || s.destroy(), this.trackedPositionsReadback = void 0, !(e != null && e.length)) return;
    const i = Math.ceil(Math.sqrt(e.length)), n = new Float32Array(i * i * 4).fill(-1);
    for (const [o, r] of e.entries())
      r !== void 0 && (n[o * 4] = r);
    !this.trackedIndicesTexture || this.trackedIndicesTexture.width !== i || this.trackedIndicesTexture.height !== i ? (this.trackedIndicesTexture && !this.trackedIndicesTexture.destroyed && this.trackedIndicesTexture.destroy(), this.trackedIndicesTexture = t.createTexture({
      width: i,
      height: i,
      format: "rgba32float"
    }), this.trackedIndicesTexture.copyImageData({
      data: n,
      bytesPerRow: C("rgba32float", i),
      mipLevel: 0,
      x: 0,
      y: 0
    })) : this.trackedIndicesTexture.copyImageData({
      data: n,
      bytesPerRow: C("rgba32float", i),
      mipLevel: 0,
      x: 0,
      y: 0
    }), (!this.trackedPositionsFbo || this.trackedPositionsFbo.width !== i || this.trackedPositionsFbo.height !== i) && (this.trackedPositionsFbo && !this.trackedPositionsFbo.destroyed && this.trackedPositionsFbo.destroy(), this.trackedPositionsFbo = t.createFramebuffer({
      width: i,
      height: i,
      colorAttachments: ["rgba32float"]
    })), this.trackPoints();
  }
  getTrackedPositionsMap(e = 2, t = !1) {
    var o;
    if (!this.trackedIndices) return /* @__PURE__ */ new Map();
    const i = this.stepVersion - this.lastTrackedReadStep > Ft;
    this.lastTrackedReadStep = this.stepVersion;
    const n = e === 3 ? this.trackedPositions3D : this.trackedPositions2D;
    if (this.isPositionsUpToDate && n) return n;
    if (t && n && !i)
      return this.trackedReadbackDimensions = e, this.isTrackedReadbackRequested = !0, n;
    if (!this.trackedPositionsFbo || this.trackedPositionsFbo.destroyed) return /* @__PURE__ */ new Map();
    this.trackedReadbackDimensions = void 0, this.isTrackedReadbackRequested = !1, (o = this.trackedPositionsReadback) == null || o.cancel(), this.isPositionsUpToDate || this.trackPoints();
    const s = this.cacheTrackedPositions(N(this.device, this.trackedPositionsFbo), e);
    return this.isPositionsUpToDate = !0, s;
  }
  /**
   * Starts a non-blocking read of the tracked positions for `resolveTrackedPositionsReadback()`
   * to collect on a later frame. Does nothing unless a `nonBlocking` read was taken since the
   * last one started, so it can run after every frame.
   */
  requestTrackedPositionsReadback() {
    var s;
    for (const o of this.trackers) o.requestReadback();
    if (!this.isTrackedReadbackRequested || !this.trackedReadbackDimensions || this.isPositionsUpToDate || !((s = this.trackedIndices) != null && s.length) || !this.trackedPositionsFbo || this.trackedPositionsFbo.destroyed) return;
    const e = this.device.gl, t = this.trackedPositionsFbo.handle;
    if (!e || !t) return;
    const { width: i, height: n } = this.trackedPositionsFbo;
    this.trackedPositionsReadback || (this.trackedPositionsReadback = new ae(e, i * n * 4)), this.trackedPositionsReadback.issue(t, 0, 0, i, n) && (this.isTrackedReadbackRequested = !1);
  }
  /** Caches the positions of a finished `requestTrackedPositionsReadback()`, if one has finished. */
  resolveTrackedPositionsReadback() {
    var t;
    for (const i of this.trackers) i.resolveReadback();
    if (!this.trackedReadbackDimensions) return;
    const e = (t = this.trackedPositionsReadback) == null ? void 0 : t.poll();
    e && this.cacheTrackedPositions(e, this.trackedReadbackDimensions);
  }
  cacheTrackedPositions(e, t) {
    if (!this.trackedIndices) return /* @__PURE__ */ new Map();
    const i = /* @__PURE__ */ new Map();
    for (let n = 0; n < e.length / 4; n += 1) {
      const s = e[n * 4], o = e[n * 4 + 1], r = e[n * 4 + 2], a = this.trackedIndices[n];
      if (s !== void 0 && o !== void 0 && a !== void 0) {
        if (!this.data.isPointIndex(a) || this.data.isPointAbsent(a)) continue;
        i.set(a, t === 3 ? [s, o, r ?? 0] : [s, o]);
      }
    }
    return this.trackedPositions2D = t === 2 ? i : void 0, this.trackedPositions3D = t === 3 ? i : void 0, i;
  }
  getSampledPointPositionsMap(e = 2) {
    if (e === 3) {
      const n = /* @__PURE__ */ new Map(), s = this.fillAndReadSampledPointsFbo();
      if (!s) return n;
      for (let o = 0; o < s.length / 4; o++) {
        const r = s[o * 4], a = this.store.is3D ? s[o * 4 + 1] : 0, l = s[o * 4 + 2], c = s[o * 4 + 3];
        r !== void 0 && r >= 0 && l !== void 0 && c !== void 0 && n.set(r, [l, c, a ?? 0]);
      }
      return n;
    }
    const t = /* @__PURE__ */ new Map(), i = this.fillAndReadSampledPointsFbo();
    if (!i) return t;
    for (let n = 0; n < i.length / 4; n++) {
      const s = i[n * 4], o = i[n * 4 + 2], r = i[n * 4 + 3];
      s !== void 0 && s >= 0 && o !== void 0 && r !== void 0 && t.set(s, [o, r]);
    }
    return t;
  }
  getSampledPoints(e = 2) {
    const t = [], i = [], n = this.fillAndReadSampledPointsFbo();
    if (!n) return { indices: t, positions: i };
    for (let s = 0; s < n.length / 4; s++) {
      const o = n[s * 4], r = this.store.is3D ? n[s * 4 + 1] : 0, a = n[s * 4 + 2], l = n[s * 4 + 3];
      o !== void 0 && o >= 0 && a !== void 0 && l !== void 0 && (t.push(o), i.push(a, l), e === 3 && i.push(r ?? 0));
    }
    return { indices: t, positions: i };
  }
  getTrackedPositionsArray(e = 2) {
    const t = [];
    if (!this.trackedIndices || !this.trackedPositionsFbo || this.trackedPositionsFbo.destroyed) return t;
    t.length = this.trackedIndices.length * e, this.isPositionsUpToDate || this.trackPoints();
    const i = N(this.device, this.trackedPositionsFbo);
    for (let n = 0; n < i.length / 4; n += 1) {
      const s = i[n * 4], o = i[n * 4 + 1], r = i[n * 4 + 2], a = this.trackedIndices[n];
      if (s !== void 0 && o !== void 0 && a !== void 0) {
        if (!this.data.isPointIndex(a) || this.data.isPointAbsent(a)) {
          t[n * e] = NaN, t[n * e + 1] = NaN, e === 3 && (t[n * e + 2] = NaN);
          continue;
        }
        t[n * e] = s, t[n * e + 1] = o, e === 3 && (t[n * e + 2] = r ?? 0);
      }
    }
    return t;
  }
  /**
   * Destroy luma.gl resources in ownership order:
   * Models -> Framebuffers -> Textures -> UniformStores -> Buffers.
   */
  destroy() {
    var e, t, i, n, s, o, r, a, l, c, d, u, f, p, m, g, v, x, k, b, I, A, w;
    for (const R of this.trackers) R.release();
    this.trackers.clear(), (e = this.drawCommand) == null || e.destroy(), this.drawCommand = void 0, (t = this.drawCoreCommand) == null || t.destroy(), this.drawCoreCommand = void 0, this.isOcclusionCullingActive = !1, (i = this.drawHighlightedCommand) == null || i.destroy(), this.drawHighlightedCommand = void 0, (n = this.interpolatePositionCommand) == null || n.destroy(), this.interpolatePositionCommand = void 0, (s = this.updatePositionCommand) == null || s.destroy(), this.updatePositionCommand = void 0, (o = this.dragPointCommand) == null || o.destroy(), this.dragPointCommand = void 0, (r = this.findPointsInRectCommand) == null || r.destroy(), this.findPointsInRectCommand = void 0, (a = this.findPointsInPolygonCommand) == null || a.destroy(), this.findPointsInPolygonCommand = void 0, (l = this.fillPickingBufferCommand) == null || l.destroy(), this.fillPickingBufferCommand = void 0, (c = this.fillSampledPointsFboCommand) == null || c.destroy(), this.fillSampledPointsFboCommand = void 0, (d = this.trackPointsCommand) == null || d.destroy(), this.trackPointsCommand = void 0, (u = this.pickingReadback) == null || u.destroy(), this.pickingReadback = void 0, (f = this.trackedPositionsReadback) == null || f.destroy(), this.trackedPositionsReadback = void 0, this.issuedPickingWindow = void 0, this.currentPositionFbo && !this.currentPositionFbo.destroyed && this.currentPositionFbo.destroy(), this.currentPositionFbo = void 0, this.previousPositionFbo && !this.previousPositionFbo.destroyed && this.previousPositionFbo.destroy(), this.previousPositionFbo = void 0, this.sourcePositionFbo && !this.sourcePositionFbo.destroyed && this.sourcePositionFbo.destroy(), this.sourcePositionFbo = void 0, this.targetPositionFbo && !this.targetPositionFbo.destroyed && this.targetPositionFbo.destroy(), this.targetPositionFbo = void 0, this.velocityFbo && !this.velocityFbo.destroyed && this.velocityFbo.destroy(), this.velocityFbo = void 0, this.searchFbo && !this.searchFbo.destroyed && this.searchFbo.destroy(), this.searchFbo = void 0, this.pickingFbo && !this.pickingFbo.destroyed && this.pickingFbo.destroy(), this.pickingFbo = void 0, this.trackedPositionsFbo && !this.trackedPositionsFbo.destroyed && this.trackedPositionsFbo.destroy(), this.trackedPositionsFbo = void 0, this.sampledPointsFbo && !this.sampledPointsFbo.destroyed && this.sampledPointsFbo.destroy(), this.sampledPointsFbo = void 0, this.currentPositionTexture && !this.currentPositionTexture.destroyed && this.currentPositionTexture.destroy(), this.currentPositionTexture = void 0, this.previousPositionTexture && !this.previousPositionTexture.destroyed && this.previousPositionTexture.destroy(), this.previousPositionTexture = void 0, this.sourcePositionTexture && !this.sourcePositionTexture.destroyed && this.sourcePositionTexture.destroy(), this.sourcePositionTexture = void 0, this.targetPositionTexture && !this.targetPositionTexture.destroyed && this.targetPositionTexture.destroy(), this.targetPositionTexture = void 0, this.velocityTexture && !this.velocityTexture.destroyed && this.velocityTexture.destroy(), this.velocityTexture = void 0, this.searchTexture && !this.searchTexture.destroyed && this.searchTexture.destroy(), this.searchTexture = void 0, this.pickingTexture && !this.pickingTexture.destroyed && this.pickingTexture.destroy(), this.pickingTexture = void 0, this.pointStatusTexture && !this.pointStatusTexture.destroyed && this.pointStatusTexture.destroy(), this.pointStatusTexture = void 0, this.pointColorsTexture && !this.pointColorsTexture.destroyed && this.pointColorsTexture.destroy(), this.pointColorsTexture = void 0, this.sizeTexture && !this.sizeTexture.destroyed && this.sizeTexture.destroy(), this.sizeTexture = void 0, this.trackedIndicesTexture && !this.trackedIndicesTexture.destroyed && this.trackedIndicesTexture.destroy(), this.trackedIndicesTexture = void 0, this.polygonPathTexture && !this.polygonPathTexture.destroyed && this.polygonPathTexture.destroy(), this.polygonPathTexture = void 0, this.imageAtlasTexture && !this.imageAtlasTexture.destroyed && this.imageAtlasTexture.destroy(), this.imageAtlasTexture = void 0, this.imageAtlasCoordsTexture && !this.imageAtlasCoordsTexture.destroyed && this.imageAtlasCoordsTexture.destroy(), this.imageAtlasCoordsTexture = void 0, this.pinnedStatusTexture && !this.pinnedStatusTexture.destroyed && this.pinnedStatusTexture.destroy(), this.pinnedStatusTexture = void 0, this.exitTexture && !this.exitTexture.destroyed && this.exitTexture.destroy(), this.exitTexture = void 0, this.previousExitData = void 0, this.hasAnyAbsentPoint = !1, (p = this.interpolatePositionUniformStore) == null || p.destroy(), this.interpolatePositionUniformStore = void 0, (m = this.updatePositionUniformStore) == null || m.destroy(), this.updatePositionUniformStore = void 0, (g = this.dragPointUniformStore) == null || g.destroy(), this.dragPointUniformStore = void 0, (v = this.drawUniformStore) == null || v.destroy(), this.drawUniformStore = void 0, (x = this.findPointsInRectUniformStore) == null || x.destroy(), this.findPointsInRectUniformStore = void 0, (k = this.findPointsInPolygonUniformStore) == null || k.destroy(), this.findPointsInPolygonUniformStore = void 0, (b = this.fillPickingBufferUniformStore) == null || b.destroy(), this.fillPickingBufferUniformStore = void 0, (I = this.fillSampledPointsUniformStore) == null || I.destroy(), this.fillSampledPointsUniformStore = void 0, (A = this.drawHighlightedUniformStore) == null || A.destroy(), this.drawHighlightedUniformStore = void 0, this.sourceColorBuffer && !this.sourceColorBuffer.destroyed && this.sourceColorBuffer.destroy(), this.sourceColorBuffer = void 0, this.targetColorBuffer && !this.targetColorBuffer.destroyed && this.targetColorBuffer.destroy(), this.targetColorBuffer = void 0, this.previousColorData = void 0, this.destroyStrokeBuffers(), (w = this.ringColorBuffer) == null || w.destroy(), this.ringColorBuffer = void 0, this.sourceSizeBuffer && !this.sourceSizeBuffer.destroyed && this.sourceSizeBuffer.destroy(), this.sourceSizeBuffer = void 0, this.targetSizeBuffer && !this.targetSizeBuffer.destroyed && this.targetSizeBuffer.destroy(), this.targetSizeBuffer = void 0, this.previousSizeData = void 0, this.sourceSizeData = void 0, this.shapeBuffer && !this.shapeBuffer.destroyed && this.shapeBuffer.destroy(), this.shapeBuffer = void 0, this.imageIndicesBuffer && !this.imageIndicesBuffer.destroyed && this.imageIndicesBuffer.destroy(), this.imageIndicesBuffer = void 0, this.imageSizesBuffer && !this.imageSizesBuffer.destroyed && this.imageSizesBuffer.destroy(), this.imageSizesBuffer = void 0, this.drawPointIndices && !this.drawPointIndices.destroyed && this.drawPointIndices.destroy(), this.drawPointIndices = void 0, this.reversedPointIndexBuffer && !this.reversedPointIndexBuffer.destroyed && this.reversedPointIndexBuffer.destroy(), this.reversedPointIndexBuffer = void 0, this.pointRenderOrderBuffer && !this.pointRenderOrderBuffer.destroyed && this.pointRenderOrderBuffer.destroy(), this.pointRenderOrderBuffer = void 0, this.renderRankBuffer && !this.renderRankBuffer.destroyed && this.renderRankBuffer.destroy(), this.renderRankBuffer = void 0, this.appliedRenderOrder = void 0, this.hoveredPointIndices && !this.hoveredPointIndices.destroyed && this.hoveredPointIndices.destroy(), this.hoveredPointIndices = void 0, this.sampledPointIndices && !this.sampledPointIndices.destroyed && this.sampledPointIndices.destroy(), this.sampledPointIndices = void 0, this.updatePositionVertexCoordBuffer && !this.updatePositionVertexCoordBuffer.destroyed && this.updatePositionVertexCoordBuffer.destroy(), this.updatePositionVertexCoordBuffer = void 0, this.interpolatePositionVertexCoordBuffer && !this.interpolatePositionVertexCoordBuffer.destroyed && this.interpolatePositionVertexCoordBuffer.destroy(), this.interpolatePositionVertexCoordBuffer = void 0, this.dragPointVertexCoordBuffer && !this.dragPointVertexCoordBuffer.destroyed && this.dragPointVertexCoordBuffer.destroy(), this.dragPointVertexCoordBuffer = void 0, this.findPointsInRectVertexCoordBuffer && !this.findPointsInRectVertexCoordBuffer.destroyed && this.findPointsInRectVertexCoordBuffer.destroy(), this.findPointsInRectVertexCoordBuffer = void 0, this.findPointsInPolygonVertexCoordBuffer && !this.findPointsInPolygonVertexCoordBuffer.destroyed && this.findPointsInPolygonVertexCoordBuffer.destroy(), this.findPointsInPolygonVertexCoordBuffer = void 0, this.drawHighlightedVertexCoordBuffer && !this.drawHighlightedVertexCoordBuffer.destroyed && this.drawHighlightedVertexCoordBuffer.destroy(), this.drawHighlightedVertexCoordBuffer = void 0, this.trackPointsVertexCoordBuffer && !this.trackPointsVertexCoordBuffer.destroyed && this.trackPointsVertexCoordBuffer.destroy(), this.trackPointsVertexCoordBuffer = void 0;
  }
  ensureSimulationResources() {
    const { store: { pointsTextureSize: e }, device: t } = this;
    if (!e) return;
    this.ensureUpdatePositionProgram();
    const i = new Float32Array(e * e * 4).fill(0);
    !this.velocityTexture || this.velocityTexture.width !== e || this.velocityTexture.height !== e ? (this.velocityFbo && !this.velocityFbo.destroyed && this.velocityFbo.destroy(), this.velocityTexture && !this.velocityTexture.destroyed && this.velocityTexture.destroy(), this.velocityTexture = t.createTexture({
      width: e,
      height: e,
      format: "rgba32float"
    }), this.velocityTexture.copyImageData({
      data: i,
      bytesPerRow: C("rgba32float", e),
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.velocityFbo = t.createFramebuffer({
      width: e,
      height: e,
      colorAttachments: [this.velocityTexture]
    })) : this.velocityTexture.copyImageData({
      data: i,
      bytesPerRow: C("rgba32float", e),
      mipLevel: 0,
      x: 0,
      y: 0
    });
  }
  createTransitionResources() {
    const { store: { pointsTextureSize: e }, device: t } = this;
    if (!e) return;
    const i = new Float32Array(e * e * 4).fill(0), n = S.SAMPLE | S.RENDER | S.COPY_SRC | S.COPY_DST;
    (!this.sourcePositionTexture || this.sourcePositionTexture.width !== e || this.sourcePositionTexture.height !== e) && (this.sourcePositionFbo && !this.sourcePositionFbo.destroyed && this.sourcePositionFbo.destroy(), this.sourcePositionTexture && !this.sourcePositionTexture.destroyed && this.sourcePositionTexture.destroy(), this.sourcePositionTexture = t.createTexture({
      width: e,
      height: e,
      format: "rgba32float",
      usage: n
    }), this.sourcePositionFbo = t.createFramebuffer({
      width: e,
      height: e,
      colorAttachments: [this.sourcePositionTexture]
    })), this.sourcePositionTexture.copyImageData({
      data: i,
      bytesPerRow: C("rgba32float", e),
      mipLevel: 0,
      x: 0,
      y: 0
    }), (!this.targetPositionTexture || this.targetPositionTexture.width !== e || this.targetPositionTexture.height !== e) && (this.targetPositionFbo && !this.targetPositionFbo.destroyed && this.targetPositionFbo.destroy(), this.targetPositionTexture && !this.targetPositionTexture.destroyed && this.targetPositionTexture.destroy(), this.targetPositionTexture = t.createTexture({
      width: e,
      height: e,
      format: "rgba32float",
      usage: n
    }), this.targetPositionFbo = t.createFramebuffer({
      width: e,
      height: e,
      colorAttachments: [this.targetPositionTexture]
    })), this.targetPositionTexture.copyImageData({
      data: i,
      bytesPerRow: C("rgba32float", e),
      mipLevel: 0,
      x: 0,
      y: 0
    }), this.interpolatePositionVertexCoordBuffer || (this.interpolatePositionVertexCoordBuffer = t.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.interpolatePositionUniformStore || (this.interpolatePositionUniformStore = new z(t, {
      interpolatePositionUniforms: {
        uniformTypes: {
          progress: "f32"
        },
        defaultUniforms: {
          progress: 0
        }
      }
    })), this.interpolatePositionCommand || (this.interpolatePositionCommand = new D(t, {
      fs: Gn,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.interpolatePositionVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0
      },
      bindings: {
        interpolatePositionUniforms: this.interpolatePositionUniformStore.getManagedUniformBuffer("interpolatePositionUniforms")
      },
      parameters: T
    }));
  }
  destroyTransitionResources() {
    var e, t;
    (e = this.interpolatePositionCommand) == null || e.destroy(), this.interpolatePositionCommand = void 0, (t = this.interpolatePositionUniformStore) == null || t.destroy(), this.interpolatePositionUniformStore = void 0, this.interpolatePositionVertexCoordBuffer && !this.interpolatePositionVertexCoordBuffer.destroyed && this.interpolatePositionVertexCoordBuffer.destroy(), this.interpolatePositionVertexCoordBuffer = void 0, this.sourcePositionFbo && !this.sourcePositionFbo.destroyed && this.sourcePositionFbo.destroy(), this.sourcePositionFbo = void 0, this.sourcePositionTexture && !this.sourcePositionTexture.destroyed && this.sourcePositionTexture.destroy(), this.sourcePositionTexture = void 0, this.targetPositionFbo && !this.targetPositionFbo.destroyed && this.targetPositionFbo.destroy(), this.targetPositionFbo = void 0, this.targetPositionTexture && !this.targetPositionTexture.destroyed && this.targetPositionTexture.destroy(), this.targetPositionTexture = void 0;
  }
  interpolatePosition(e) {
    if (!this.interpolatePositionCommand || !this.interpolatePositionUniformStore || !this.sourcePositionTexture || this.sourcePositionTexture.destroyed || !this.targetPositionTexture || this.targetPositionTexture.destroyed || !this.currentPositionFbo || this.currentPositionFbo.destroyed) return;
    this.interpolatePositionUniformStore.setUniforms({
      interpolatePositionUniforms: {
        progress: e
      }
    }), this.interpolatePositionCommand.setBindings({
      sourceTexture: this.sourcePositionTexture,
      targetTexture: this.targetPositionTexture
    });
    const t = this.device.beginRenderPass({
      framebuffer: this.currentPositionFbo
    });
    this.interpolatePositionCommand.draw(t), t.end(), this.isPositionsUpToDate = !1, this.positionVersion++, this.areClusterCentroidsUpToDate = !1;
  }
  destroySimulationResources() {
    var e, t;
    (e = this.updatePositionCommand) == null || e.destroy(), this.updatePositionCommand = void 0, (t = this.updatePositionUniformStore) == null || t.destroy(), this.updatePositionUniformStore = void 0, this.updatePositionVertexCoordBuffer && !this.updatePositionVertexCoordBuffer.destroyed && this.updatePositionVertexCoordBuffer.destroy(), this.updatePositionVertexCoordBuffer = void 0, this.velocityFbo && !this.velocityFbo.destroyed && this.velocityFbo.destroy(), this.velocityFbo = void 0, this.velocityTexture && !this.velocityTexture.destroyed && this.velocityTexture.destroy(), this.velocityTexture = void 0;
  }
  swapFbo() {
    if (!this.currentPositionTexture || this.currentPositionTexture.destroyed || !this.previousPositionTexture || this.previousPositionTexture.destroyed || !this.currentPositionFbo || this.currentPositionFbo.destroyed || !this.previousPositionFbo || this.previousPositionFbo.destroyed)
      return;
    const e = this.previousPositionTexture, t = this.previousPositionFbo;
    this.previousPositionTexture = this.currentPositionTexture, this.previousPositionFbo = this.currentPositionFbo, this.currentPositionTexture = e, this.currentPositionFbo = t, this.areClusterCentroidsUpToDate = !1;
  }
  getRingUniforms() {
    return {
      ringDefaultColor: B(this.store.outlinedPointRingColor, [1, 1, 1, 1]),
      ringDefaultShade: this.store.outlinedPointRingShade,
      ringContrast: Number.isFinite(this.config.outlinedPointRingContrast) ? Math.min(1, Math.max(0, this.config.outlinedPointRingContrast)) : E.outlinedPointRingContrast
    };
  }
  hasStrokes() {
    const e = this.config.pointDefaultStrokeWidth > 0, t = this.transition ? this.transition.isActiveFor(F.PointStrokeWidths) || this.transition.isPendingFor(F.PointStrokeWidths) && this.transition.duration > 0 : this.shouldAnimateStrokeWidths && this.transitionProgress < 1;
    return this.targetStrokeWidthIsPositive || e && this.targetStrokeWidthUsesDefault || t && (this.sourceStrokeWidthIsPositive || e && this.sourceStrokeWidthUsesDefault);
  }
  destroyStrokeBuffers() {
    for (const e of [this.sourceStrokeColorBuffer, this.targetStrokeColorBuffer, this.sourceStrokeWidthBuffer, this.targetStrokeWidthBuffer])
      e && !e.destroyed && e.destroy();
    this.sourceStrokeColorBuffer = void 0, this.targetStrokeColorBuffer = void 0, this.previousStrokeColorData = void 0, this.sourceStrokeWidthBuffer = void 0, this.targetStrokeWidthBuffer = void 0, this.previousStrokeWidthData = void 0;
  }
  /**
   * Makes sure the GPU has current and previous position textures at the right size.
   * This method only allocates; `updatePositions()` is responsible for putting data in them.
   */
  /**
   * Stroke defaults for the vertex shader. `strokeDefaultShade` is the derivation direction
   * (0 auto per point, -1 darken, 1 lighten) or 2 when `pointDefaultStrokeColor` is an explicit
   * color, carried in `strokeDefaultColor` (parsed once per config change by the store). The
   * default width stays in CSS px; the shader scales it by `ratio`.
   */
  getStrokeUniforms() {
    const { config: e, store: t } = this, i = t.pointDefaultStrokeRgba;
    return {
      strokeContrast: Math.min(1, Math.max(0, e.pointStrokeContrast)),
      strokeDefaultShade: i ? 2 : t.pointDefaultStrokeShade,
      strokeDefaultWidth: Math.max(0, e.pointDefaultStrokeWidth),
      strokeDefaultColor: i ?? [0, 0, 0, 1]
    };
  }
  ensurePositionTextures(e) {
    (!this.currentPositionTexture || this.currentPositionTexture.width !== e || this.currentPositionTexture.height !== e) && (this.currentPositionTexture && !this.currentPositionTexture.destroyed && this.currentPositionTexture.destroy(), this.currentPositionFbo && !this.currentPositionFbo.destroyed && this.currentPositionFbo.destroy(), this.currentPositionTexture = this.device.createTexture({
      width: e,
      height: e,
      format: "rgba32float"
    }), this.currentPositionFbo = this.device.createFramebuffer({
      width: e,
      height: e,
      colorAttachments: [this.currentPositionTexture]
    })), (!this.previousPositionTexture || this.previousPositionTexture.width !== e || this.previousPositionTexture.height !== e) && (this.previousPositionTexture && !this.previousPositionTexture.destroyed && this.previousPositionTexture.destroy(), this.previousPositionFbo && !this.previousPositionFbo.destroyed && this.previousPositionFbo.destroy(), this.previousPositionTexture = this.device.createTexture({
      width: e,
      height: e,
      format: "rgba32float"
    }), this.previousPositionFbo = this.device.createFramebuffer({
      width: e,
      height: e,
      colorAttachments: [this.previousPositionTexture]
    }));
  }
  /** CPU→GPU upload of position data into an existing RGBA32F texture. */
  writePositionTexture(e, t, i) {
    e.copyImageData({
      data: t,
      bytesPerRow: C("rgba32float", i),
      mipLevel: 0,
      x: 0,
      y: 0
    });
  }
  /**
   * (Re)creates the picking buffer to match the current screen size, at
   * `PICKING_RESOLUTION_SCALE` of it and capped at
   * `MAX_PICKING_BUFFER_DIMENSION` (a few CSS px of pick tolerance is enough,
   * and rgba32float at full retina resolution would cost tens of MB).
   * Returns `false` while the screen size is unknown.
   */
  ensurePickingBuffer() {
    var a;
    const { device: e, store: t } = this, [i, n] = t.screenSize;
    if (!i || !n) return !1;
    const s = Math.min(Ne, Yn / Math.max(i, n)), o = Math.max(M, Math.ceil(i * s)), r = Math.max(M, Math.ceil(n * s));
    return this.pickingTexture && !this.pickingTexture.destroyed && this.pickingTexture.width === o && this.pickingTexture.height === r || ((a = this.pickingReadback) == null || a.cancel(), this.issuedPickingWindow = void 0, this.pickingFbo && !this.pickingFbo.destroyed && this.pickingFbo.destroy(), this.pickingTexture && !this.pickingTexture.destroyed && this.pickingTexture.destroy(), this.pickingTexture = e.createTexture({
      width: o,
      height: r,
      format: "rgba32float",
      usage: S.SAMPLE | S.RENDER
    }), this.pickingFbo = e.createFramebuffer({
      width: o,
      height: r,
      colorAttachments: [this.pickingTexture],
      depthStencilAttachment: "depth16unorm"
    }), this.isPickingBufferStale = !0), !0;
  }
  /**
   * The cursor-centered read window in picking-buffer pixels, clamped inside
   * the buffer (`screenMousePosition` is already bottom-left-origin CSS px,
   * matching the framebuffer orientation).
   */
  getPickingWindow() {
    if (!this.pickingFbo || this.pickingFbo.destroyed) return;
    const [e, t] = this.store.screenSize;
    if (!e || !t) return;
    const i = this.store.screenMousePosition[0] * (this.pickingFbo.width / e), n = this.store.screenMousePosition[1] * (this.pickingFbo.height / t), s = Math.floor(M / 2), o = Math.min(Math.max(Math.round(i) - s, 0), this.pickingFbo.width - M), r = Math.min(Math.max(Math.round(n) - s, 0), this.pickingFbo.height - M);
    return { x: o, y: r, centerX: i, centerY: n };
  }
  /**
   * Scans a window of [index, x, y, z] pixels and returns the valid candidate
   * closest to the cursor (in 3D each pixel already holds the nearest point at
   * that location, thanks to the depth test in the fill pass).
   */
  resolvePickedPoint(e, t, i) {
    let n = -1, s = [0, 0, 0], o = 1 / 0;
    for (let r = 0; r < M; r += 1)
      for (let a = 0; a < M; a += 1) {
        const l = (r * M + a) * 4, c = e[l];
        if (c < 0) continue;
        const d = a + 0.5 - t, u = r + 0.5 - i, f = d * d + u * u;
        f < o && (o = f, n = c, s = [e[l + 1], e[l + 2], e[l + 3]]);
      }
    if (!(n < 0))
      return {
        index: n,
        position: this.store.is3D ? s : [s[0], s[1]]
      };
  }
  ensureUpdatePositionProgram() {
    const { device: e, config: t, store: i } = this;
    this.updatePositionVertexCoordBuffer || (this.updatePositionVertexCoordBuffer = e.createBuffer({
      data: new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1])
    })), this.updatePositionUniformStore || (this.updatePositionUniformStore = new z(e, {
      updatePositionUniforms: {
        uniformTypes: {
          // Order MUST match shader declaration order (std140 layout)
          friction: "f32",
          spaceSize: "f32"
        },
        defaultUniforms: {
          friction: Number.isFinite(t.simulationFriction) ? t.simulationFriction : E.simulationFriction,
          spaceSize: i.adjustedSpaceSize
        }
      }
    })), this.updatePositionCommand || (this.updatePositionCommand = new D(e, {
      fs: Wn,
      vs: U,
      topology: "triangle-strip",
      vertexCount: 4,
      attributes: {
        vertexCoord: this.updatePositionVertexCoordBuffer
      },
      bufferLayout: [
        { name: "vertexCoord", format: "float32x2" }
      ],
      defines: {
        USE_UNIFORM_BUFFERS: !0,
        ...i.is3D ? { SPACE_3D: !0 } : {}
      },
      bindings: {
        // Create uniform buffer binding
        // Update it later by calling uniformStore.setUniforms()
        updatePositionUniforms: this.updatePositionUniformStore.getManagedUniformBuffer("updatePositionUniforms")
        // All texture bindings will be set dynamically in updatePosition() method
      },
      parameters: T
    }));
  }
  /**
   * Runs the sampled-points fill pass and reads it back.
   * Pixel layout: `[index, 1 (2D) or z (3D), x, y]`; cells no point wrote keep index `-1`.
   */
  fillAndReadSampledPointsFbo() {
    if (!(!this.sampledPointsFbo || this.sampledPointsFbo.destroyed)) {
      if (this.fillSampledPointsFboCommand && this.fillSampledPointsUniformStore) {
        if (!this.currentPositionTexture || this.currentPositionTexture.destroyed || (this.fillSampledPointsFboCommand.setVertexCount(this.data.pointsNumber ?? 0), this.exitTexture || this.updateExit(), !this.exitTexture || this.exitTexture.destroyed)) return;
        this.fillSampledPointsUniformStore.setUniforms({
          fillSampledPointsUniforms: {
            pointsTextureSize: this.store.pointsTextureSize ?? 0,
            transformationMatrix: this.store.transformationMatrix4x4,
            spaceSize: this.store.adjustedSpaceSize,
            screenSize: L(this.store.screenSize, [0, 0])
          }
        }), this.fillSampledPointsFboCommand.setBindings({
          positionsTexture: this.currentPositionTexture,
          exitTexture: this.exitTexture
        });
        const e = this.device.beginRenderPass({
          framebuffer: this.sampledPointsFbo,
          clearColor: [-1, 0, 0, 0]
        });
        this.fillSampledPointsFboCommand.draw(e), e.end();
      }
      return N(this.device, this.sampledPointsFbo);
    }
  }
  rescaleInitialNodePositions() {
    if (this.data.pointDimensions === 3) {
      this.rescaleInitialNodePositions3D();
      return;
    }
    const e = this.store.adjustedSpaceSize;
    if (!this.data.pointPositions || !e) return;
    const t = this.data.pointPositions, i = t.length / 2;
    let n = 1 / 0, s = -1 / 0, o = 1 / 0, r = -1 / 0;
    for (let v = 0; v < t.length; v += 2) {
      const x = t[v], k = t[v + 1];
      ie(t, v / 2) || (n = Math.min(n, x), s = Math.max(s, x), o = Math.min(o, k), r = Math.max(r, k));
    }
    if (!Number.isFinite(n)) {
      this.scaleX = void 0, this.scaleY = void 0;
      return;
    }
    const a = s - n, l = r - o, c = Math.max(a, l);
    if (c === 0) {
      const v = e / 2;
      this.scaleX = (x) => x - n + v, this.scaleY = (x) => x - o + v;
      for (let x = 0; x < i; x++)
        ie(t, x) || (this.data.pointPositions[x * 2] = this.scaleX(t[x * 2]), this.data.pointPositions[x * 2 + 1] = this.scaleY(t[x * 2 + 1]));
      return;
    }
    if (c > e) {
      this.scaleX = void 0, this.scaleY = void 0;
      return;
    }
    const d = e * e * 1e-3, u = i > d ? e * Math.max(1.2, Math.sqrt(i) / e) : e * 0.1, f = u / c, p = (e - u) / 2, m = (c - a) / 2 * f + p, g = (c - l) / 2 * f + p;
    this.scaleX = (v) => (v - n) * f + m, this.scaleY = (v) => (v - o) * f + g;
    for (let v = 0; v < i; v++)
      ie(t, v) || (this.data.pointPositions[v * 2] = this.scaleX(t[v * 2]), this.data.pointPositions[v * 2 + 1] = this.scaleY(t[v * 2 + 1]));
  }
  /**
   * 3D counterpart of {@link rescaleInitialNodePositions}: fits arbitrary-scale `[x, y, z, ...]`
   * input into the `[0, spaceSize]` cube with a single uniform scale factor (preserving the point
   * cloud's shape) and centers it. Keeps out-of-range input inside the simulation's position clamp.
   * The 2D-only `scaleX`/`scaleY` helpers (d3-zoom space mapping) are left undefined in 3D mode.
   */
  rescaleInitialNodePositions3D() {
    const e = this.store.adjustedSpaceSize, t = this.data.pointPositions;
    if (!t || !e) return;
    this.scaleX = void 0, this.scaleY = void 0;
    const i = t.length / 3;
    let n = 1 / 0, s = -1 / 0, o = 1 / 0, r = -1 / 0, a = 1 / 0, l = -1 / 0;
    for (let g = 0; g < t.length; g += 3) {
      const v = t[g], x = t[g + 1], k = t[g + 2];
      n = Math.min(n, v), s = Math.max(s, v), o = Math.min(o, x), r = Math.max(r, x), a = Math.min(a, k), l = Math.max(l, k);
    }
    const c = Math.max(s - n, r - o, l - a);
    if (!(c > 0) || c > e) return;
    const u = e * 0.8 / c, f = (e - (s - n) * u) / 2, p = (e - (r - o) * u) / 2, m = (e - (l - a) * u) / 2;
    for (let g = 0; g < i; g++)
      t[g * 3] = (t[g * 3] - n) * u + f, t[g * 3 + 1] = (t[g * 3 + 1] - o) * u + p, t[g * 3 + 2] = (t[g * 3 + 2] - a) * u + m;
  }
  /**
   * (Re)builds the buffers that carry the point draw order — `GraphData.pointRenderOrder`,
   * or index order when it is unset:
   * - `pointRenderOrderBuffer`, the order back to front, bound to the point draw (the
   *   standard, fringe, both highlight passes and the host picking pass), the picking fill
   *   and the label-sampling fill, so each paints points in that order. It exists only while
   *   a custom order is set; without one those passes draw unindexed, in index order.
   * - `reversedPointIndexBuffer`, the order front to back, for the occlusion core pass.
   * - `renderRankBuffer`, each point's position in the order. The 2D draw shader turns it
   *   into depth, so the depth-tested core and fringe passes agree on which point is on top.
   * Runs from `updatePositions()` (the point count may have changed) and from every
   * `Graph.create()`; a no-op unless the point count or the resolved order changed.
   */
  updateRenderOrder() {
    var d, u, f, p, m, g, v, x, k;
    const { device: e, data: t, store: i } = this, n = t.pointsNumber ?? 0;
    if (n === 0) return;
    const s = n * 4, o = ((d = t.pointRenderOrder) == null ? void 0 : d.length) === n ? t.pointRenderOrder : void 0;
    if (o === this.appliedRenderOrder && ((u = this.renderRankBuffer) == null ? void 0 : u.byteLength) === s && ((f = this.reversedPointIndexBuffer) == null ? void 0 : f.byteLength) === s) return;
    this.appliedRenderOrder = o;
    const r = new Float32Array(n), a = new Uint32Array(n);
    if (o)
      for (let b = 0; b < n; b++) {
        const I = o[b];
        r[I] = b, a[n - 1 - b] = I;
      }
    else
      for (let b = 0; b < n; b++)
        r[b] = b, a[b] = n - 1 - b;
    this.renderRankBuffer = Ge(e, this.renderRankBuffer, r), i.is3D || (p = this.drawCommand) == null || p.setAttributes({ renderRank: this.renderRankBuffer }), (m = this.drawCoreCommand) == null || m.setAttributes({ renderRank: this.renderRankBuffer }), this.reversedPointIndexBuffer = this.writeIndexBuffer(this.reversedPointIndexBuffer, a), (g = this.drawCoreCommand) == null || g.setIndexBuffer(this.reversedPointIndexBuffer);
    const l = this.pointRenderOrderBuffer;
    this.pointRenderOrderBuffer = o ? this.writeIndexBuffer(l, o) : void 0;
    const c = this.pointRenderOrderBuffer ?? null;
    (v = this.drawCommand) == null || v.setIndexBuffer(c), (x = this.fillPickingBufferCommand) == null || x.setIndexBuffer(c), (k = this.fillSampledPointsFboCommand) == null || k.setIndexBuffer(c), !o && l && !l.destroyed && l.destroy(), this.isPickingBufferStale = !0;
  }
  /**
   * Creates, resizes, or rewrites a uint32 element index buffer so it holds exactly
   * `data`. A rewrite keeps the buffer, so models already holding it see the new
   * contents; a new buffer must be passed to each model's `setIndexBuffer`.
   */
  writeIndexBuffer(e, t) {
    return !e || e.destroyed || e.byteLength !== t.byteLength ? (e && !e.destroyed && e.destroy(), this.device.createBuffer({ data: t, usage: P.INDEX | P.COPY_DST })) : (e.write(t), e);
  }
}
class Qn {
  constructor(e) {
    this.isDestroyed = !1, this.dimensions = 2, this.gatheredVersion = -1, this.cachedVersion = -1, this.cachedPointList = -1, this.issuedVersion = -1, this.issuedPointList = -1, this.isReadbackWanted = !1, this.indices = [...e];
  }
  get isReadbackPending() {
    var e;
    return ((e = this.readback) == null ? void 0 : e.isPending) ?? !1;
  }
  cancelReadback() {
    var e;
    (e = this.readback) == null || e.cancel(), this.issuedVersion = -1, this.isReadbackWanted = !0;
  }
  get hasPendingReadback() {
    var e;
    return ((e = this.readback) == null ? void 0 : e.inFlight) ?? !1;
  }
  positions(e) {
    var s, o;
    const { host: t } = this;
    if (!t || !this.indices.length) return /* @__PURE__ */ new Map();
    this.dimensions !== ((e == null ? void 0 : e.dimensions) ?? 2) && (this.dimensions = (e == null ? void 0 : e.dimensions) ?? 2, this.cached = void 0), this.resolveReadback();
    const i = t.positionVersion, n = t.pointListVersion;
    return this.cached && this.cachedVersion === i && this.cachedPointList === n ? this.cached : e != null && e.nonBlocking && this.cached ? (this.cachedPointList !== n && this.dropGonePoints(), this.isReadbackWanted = !0, this.issuedVersion !== i && !(((s = t.requestTick) == null ? void 0 : s.call(t)) ?? !1) && this.requestReadback(), this.cached) : !this.positionsFbo || this.positionsFbo.destroyed ? /* @__PURE__ */ new Map() : (this.isReadbackWanted = !1, (o = this.readback) == null || o.cancel(), this.gather(), this.cached = this.buildMap(N(t.device, this.positionsFbo)), this.cachedVersion = i, this.cachedPointList = n, this.issuedVersion = i, this.cached);
  }
  positionsArray(e) {
    const t = (e == null ? void 0 : e.dimensions) ?? 2, { host: i, indices: n } = this;
    if (!i || !n.length || !this.positionsFbo || this.positionsFbo.destroyed) return [];
    const s = new Array(n.length * t);
    this.gather();
    const o = N(i.device, this.positionsFbo);
    for (let r = 0, a = n.length; r < a; r += 1) {
      const l = n[r], c = !i.data.isPointIndex(l) || i.data.isPointAbsent(l);
      s[r * t] = c ? NaN : o[r * 4], s[r * t + 1] = c ? NaN : o[r * 4 + 1], t === 3 && (s[r * t + 2] = c ? NaN : o[r * 4 + 2]);
    }
    return s;
  }
  setIndices(e) {
    var t;
    this.isDestroyed || (this.indices = [...e], this.cached = void 0, this.cachedVersion = -1, this.issuedVersion = -1, this.isReadbackWanted = !1, (t = this.readback) == null || t.destroy(), this.readback = void 0, this.allocate());
  }
  destroy() {
    if (this.isDestroyed) return;
    this.isDestroyed = !0;
    const { host: e } = this;
    this.release(), e == null || e.removeTracker(this);
  }
  attach(e) {
    return this.isDestroyed ? !1 : (this.host = e, this.allocate(), !0);
  }
  release() {
    var e;
    (e = this.readback) == null || e.destroy(), this.readback = void 0, this.positionsFbo && !this.positionsFbo.destroyed && this.positionsFbo.destroy(), this.positionsFbo = void 0, this.indicesTexture && !this.indicesTexture.destroyed && this.indicesTexture.destroy(), this.indicesTexture = void 0, this.cached = void 0, this.host = void 0;
  }
  gather() {
    const { host: e } = this;
    !e || !this.indices.length || this.gatheredVersion !== e.positionVersion && (!this.indicesTexture || this.indicesTexture.destroyed || !this.positionsFbo || this.positionsFbo.destroyed || e.gatherTrackedPositions(this.indicesTexture, this.positionsFbo) && (this.gatheredVersion = e.positionVersion));
  }
  requestReadback() {
    const { host: e } = this;
    if (!e || !this.isReadbackWanted || !this.indices.length) return;
    const t = e.positionVersion;
    if (this.issuedVersion === t || !this.positionsFbo || this.positionsFbo.destroyed) return;
    const i = e.device.gl, n = this.positionsFbo.handle;
    if (!i || !n) return;
    this.gather();
    const { width: s, height: o } = this.positionsFbo;
    this.readback || (this.readback = new ae(i, s * o * 4)), this.readback.issue(n, 0, 0, s, o) && (this.issuedVersion = t, this.issuedPointList = e.pointListVersion, this.isReadbackWanted = !1);
  }
  resolveReadback() {
    var i;
    const { host: e } = this;
    if (!e || !((i = this.readback) != null && i.inFlight)) return;
    if (this.issuedPointList !== e.pointListVersion) {
      this.readback.cancel(), this.issuedVersion = -1, this.isReadbackWanted = !0;
      return;
    }
    const t = this.readback.poll();
    t ? (this.cached = this.buildMap(t), this.cachedVersion = this.issuedVersion, this.cachedPointList = this.issuedPointList) : this.readback.inFlight || (this.issuedVersion = -1);
  }
  allocate() {
    var s, o;
    const { host: e, indices: t } = this;
    if (!e) return;
    if (!t.length) {
      (s = this.positionsFbo) == null || s.destroy(), this.positionsFbo = void 0, (o = this.indicesTexture) == null || o.destroy(), this.indicesTexture = void 0;
      return;
    }
    const i = Math.ceil(Math.sqrt(t.length)), n = new Float32Array(i * i * 4).fill(-1);
    for (const [r, a] of t.entries()) n[r * 4] = a;
    (!this.indicesTexture || this.indicesTexture.destroyed || this.indicesTexture.width !== i) && (this.indicesTexture && !this.indicesTexture.destroyed && this.indicesTexture.destroy(), this.indicesTexture = e.device.createTexture({ width: i, height: i, format: "rgba32float" })), this.indicesTexture.copyImageData({
      data: n,
      bytesPerRow: C("rgba32float", i),
      mipLevel: 0,
      x: 0,
      y: 0
    }), (!this.positionsFbo || this.positionsFbo.destroyed || this.positionsFbo.width !== i) && (this.positionsFbo && !this.positionsFbo.destroyed && this.positionsFbo.destroy(), this.positionsFbo = e.device.createFramebuffer({
      width: i,
      height: i,
      colorAttachments: ["rgba32float"]
    })), this.gatheredVersion = -1, this.gather();
  }
  dropGonePoints() {
    const { host: e, cached: t } = this;
    if (!e || !t) return;
    const i = /* @__PURE__ */ new Map();
    for (const [n, s] of t)
      e.data.isPointIndex(n) && (e.data.isPointAbsent(n) || i.set(n, s));
    this.cached = i, this.cachedPointList = e.pointListVersion;
  }
  buildMap(e) {
    const { host: t, indices: i } = this, n = /* @__PURE__ */ new Map();
    if (!t) return n;
    for (let s = 0, o = i.length; s < o; s += 1) {
      const r = i[s], a = e[s * 4], l = e[s * 4 + 1];
      a === void 0 || l === void 0 || t.data.isPointIndex(r) && (t.data.isPointAbsent(r) || n.set(r, this.dimensions === 3 ? [a, l, e[s * 4 + 2]] : [a, l]));
    }
    return n;
  }
}
class Jn {
  /**
   * Create a new simulation.
   * @param config - Optional configuration. Unset properties use default values.
   * @param devicePromise - Optional externally created luma.gl device (to share a
   *   device with a host renderer). Without it the simulation creates its own
   *   device on a detached canvas.
   * @param sharedConfigInternal - `Graph` passes its own config object here so
   *   both classes observe the same configuration. @internal
   */
  constructor(e, t, i) {
    if (this.isReady = !1, this.isForceAttractorUpdateNeeded = !1, this.isPointPositionsUpdateNeeded = !1, this.isPointSizeUpdateNeeded = !1, this.isForceManyBodyUpdateNeeded = !1, this.isForceLinkUpdateNeeded = !1, this.isForceCenterUpdateNeeded = !1, this.isPointClusterUpdateNeeded = !1, this.isForceCollisionReady = !1, this._isDestroyed = !1, i ? this.config = i : (this.config = je(), e && ke(this.config, e)), this.store = new ci(), this.store.spaceDimensions = this.config.spaceDimensions, this.store.adjustSpaceSize(this.config.spaceSize), this.data = new xi(this.config), t)
      this.deviceInitPromise = t, this.shouldDestroyDevice = !1;
    else {
      const s = document.createElement("canvas");
      this.deviceInitPromise = this.createDevice(s), this.shouldDestroyDevice = !0;
    }
    const n = this.deviceInitPromise.then((s) => {
      var o;
      return this._isDestroyed ? (this.shouldDestroyDevice && ((o = s.canvasContext) == null || o.destroy(), s.destroy()), s) : (this._device = s, this.store.setWebGLMaxTextureSize(s.limits.maxTextureDimension2D), this.store.maxPointSize = Oe(s, this.config.pixelRatio), this.store.isSimulationRunning = this.config.enableSimulation, this.points = new $n(s, this.config, this.store, this.data), this.points.withHostState = (r) => this.withExternalDeviceState(r), this.points.requestTick = () => {
        var r;
        return ((r = this.requestTick) == null ? void 0 : r.call(this)) ?? !1;
      }, this.config.enableSimulation && this.ensureSimulationModules(), this.clusters = new Ln(s, this.config, this.store, this.data, this.points), this.config.randomSeed !== void 0 && this.store.addRandomSeed(this.config.randomSeed), this.isReady = !0, s);
    }).catch((s) => {
      throw this._device = void 0, this.isReady = !1, console.error("Device initialization failed:", s), s;
    });
    this.ready = n.then(() => {
    });
  }
  /** The luma.gl device the simulation runs on. @internal */
  get device() {
    return this._device;
  }
  /** Whether `destroy()` will destroy the device (it was created internally). @internal */
  get ownsDevice() {
    return this.shouldDestroyDevice;
  }
  /**
   * Returns the current simulation progress
   */
  get progress() {
    return this._isDestroyed ? 0 : this.store.simulationProgress;
  }
  /**
   * A value that gives information about the running simulation status.
   */
  get isSimulationRunning() {
    return this._isDestroyed ? !1 : this.store.isSimulationRunning;
  }
  /** Whether a non-blocking cluster-centroid copy is still awaiting the GPU. @internal */
  get hasPendingCentroidReadback() {
    var e;
    return ((e = this.clusters) == null ? void 0 : e.hasPendingCentroidReadback) ?? !1;
  }
  /**
   * Partially updates the simulation configuration. Only the provided properties
   * change; all other properties retain their current values.
   *
   * @note Instances composed by a `Graph` are configured through
   * `Graph.setConfig` instead — the two share one configuration object.
   */
  setConfig(e) {
    var i;
    if (this._isDestroyed || this.ensureDevice(() => this.setConfig(e))) return;
    const t = { ...this.config };
    ke(this.config, e, !0), this.applyEnableSimulationConfigChange(t), this.setSpaceDimensions(this.config.spaceDimensions), t.pointDefaultSize !== this.config.pointDefaultSize && (this.data.updatePointSize(), (i = this.points) == null || i.updateSize()), (t.simulationCollisionRadius !== this.config.simulationCollisionRadius || t.simulationCollisionPadding !== this.config.simulationCollisionPadding || (this.config.simulationCollisionRadius === void 0 || this.config.simulationCollisionRadius === 0) && t.pointDefaultSize !== this.config.pointDefaultSize) && (this.isForceCollisionReady = !1), t.spaceSize !== this.config.spaceSize && (this.store.adjustSpaceSize(this.config.spaceSize), this.isForceCollisionReady = !1, this.markForcesDirty(), this.update(this.store.isSimulationRunning ? this.store.alpha : 0));
  }
  /**
   * Sets the positions for the simulation points — flat `[x0, y0, x1, y1, …]`,
   * as in `Graph.setPointPositions` (see it for the NaN-absence contract).
   * Takes effect on the next `applyData()`.
   */
  setPointPositions(e, t) {
    if (this._isDestroyed || this.ensureDevice(() => this.setPointPositions(e, t))) return;
    const { dimensions: i = 2, dontRescale: n } = t ?? {};
    let s = e;
    s.length % i !== 0 && (console.warn(`cosmos.gl: \`setPointPositions\` expects ${i} coordinates per point; truncating the incomplete trailing point`), s = s.subarray(0, s.length - s.length % i)), this.data.inputPointPositions = s, this.data.inputPointDimensions = i, this.points.shouldSkipRescale = n, this.markPointPositionsDirty();
  }
  /** Per-point soft position targets. NaN coordinates disable a target; arrays apply on the next data update. */
  setPointAttractors(e, t) {
    this._isDestroyed || this.ensureDevice(() => this.setPointAttractors(e, t)) || (this.data.inputPointAttractors = e, this.data.inputPointAttractorDimensions = (t == null ? void 0 : t.dimensions) ?? 2, this.isForceAttractorUpdateNeeded = !0);
  }
  /** Per-point attraction coefficients. Missing or NaN values use 1. */
  setPointAttractorStrength(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointAttractorStrength(e)) || (this.data.inputPointAttractorStrength = e, this.isForceAttractorUpdateNeeded = !0);
  }
  /**
   * Sets the sizes for the simulation points — the collision force derives point
   * radii from sizes when `simulationCollisionRadius` is unset.
   * Takes effect on the next `applyData()`.
   */
  setPointSizes(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointSizes(e)) || (this.data.inputPointSizes = e, this.isPointSizeUpdateNeeded = !0);
  }
  /**
   * Sets the links — flat `[source0, target0, source1, target1, …]` of point
   * indices, as in `Graph.setLinks`. Takes effect on the next `applyData()`.
   */
  setLinks(e) {
    this._isDestroyed || this.ensureDevice(() => this.setLinks(e)) || (this.data.inputLinks = e, this.isForceLinkUpdateNeeded = !0);
  }
  /** Sets per-link spring strength coefficients, as in `Graph.setLinkStrength`. */
  setLinkStrength(e) {
    this._isDestroyed || this.ensureDevice(() => this.setLinkStrength(e)) || (this.data.inputLinkStrength = e, this.isForceLinkUpdateNeeded = !0);
  }
  /** Sets the cluster index for each point, as in `Graph.setPointClusters`. */
  setPointClusters(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointClusters(e)) || (this.data.inputPointClusters = e, this.isPointClusterUpdateNeeded = !0);
  }
  /** Sets fixed cluster positions, as in `Graph.setClusterPositions`. */
  setClusterPositions(e, t) {
    this._isDestroyed || this.ensureDevice(() => this.setClusterPositions(e, t)) || (this.data.inputClusterPositions = e, this.data.inputClusterPositionsDimensions = (t == null ? void 0 : t.dimensions) ?? 2, this.isPointClusterUpdateNeeded = !0);
  }
  /** Sets per-point cluster force coefficients, as in `Graph.setPointClusterStrength`. */
  setPointClusterStrength(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointClusterStrength(e)) || (this.data.inputClusterStrength = e, this.isPointClusterUpdateNeeded = !0);
  }
  /**
   * Sets which points are pinned (fixed) in position. See `Graph.setPinnedPoints`.
   * @param pinnedIndices - Point indices to pin; `[]` or `null` unpins all points.
   */
  setPinnedPoints(e) {
    var n;
    if (this._isDestroyed || this.ensureDevice(() => this.setPinnedPoints(e))) return;
    const t = e == null ? void 0 : e.filter((s) => Number.isInteger(s) && s >= 0), i = t && t.length > 0 ? [...new Set(t)] : void 0;
    this.data.inputPinnedPoints = i, (n = this.points) == null || n.updatePinnedStatus();
  }
  /**
   * Pins or unpins a single point with a one-texel GPU write — no full rebuild.
   * See `Graph.setPinnedPoint`.
   */
  setPinnedPoint(e, t) {
    var i;
    this._isDestroyed || this.ensureDevice(() => this.setPinnedPoint(e, t)) || !Number.isInteger(e) || e < 0 || (this.data.setPointPinned(e, t), (i = this.points) == null || i.setPointPinnedStatus(e, t));
  }
  /**
   * Whether a point index is in the pinned set. See `Graph.isPointPinned`.
   */
  isPointPinned(e) {
    return this._isDestroyed ? !1 : this.data.isPointPinned(e);
  }
  /**
   * Moves a single point with a one-texel GPU write into the live simulation
   * state. See `Graph.setPointPosition` for the full contract.
   */
  setPointPosition(e, t, i, n) {
    this.setPointPositionsByIndices([e], n === void 0 ? [t, i] : [t, i, n], { dimensions: n === void 0 ? 2 : 3 });
  }
  /**
   * Batched form of `setPointPosition`. See `Graph.setPointPositionsByIndices`.
   */
  setPointPositionsByIndices(e, t, i) {
    if (this._isDestroyed || this.ensureDevice(() => this.setPointPositionsByIndices(e, t, i))) return;
    const n = (i == null ? void 0 : i.dimensions) ?? this.store.spaceDimensions;
    if (e.length * n !== t.length) {
      console.warn(`setPointPositionsByIndices: expected ${e.length * n} coordinates for ${e.length} indices, got ${t.length}. Call ignored.`);
      return;
    }
    const s = this.points;
    s && this.withExternalDeviceState(() => {
      s.setPointPositionsByIndices(e, t, n), s.trackPoints();
    });
  }
  /**
   * Applies pending data changes (positions, links, sizes, clusters, pinning)
   * to the GPU. The standalone counterpart of `Graph.render()`: call it after
   * the `set*` methods, before stepping.
   *
   * @param simulationAlpha - Optional alpha value to set:
   *   positive reheats, `0` freezes, `undefined` keeps the current alpha.
   */
  applyData(e) {
    this._isDestroyed || this.ensureDevice(() => this.applyData(e)) || this.update(e);
  }
  /**
   * Start or reheat the simulation with the given alpha. Fires
   * `onSimulationStart` when the simulation was not already running.
   * @param alpha Value from 0 to 1. The higher the value, the more initial energy the simulation will get.
   */
  start(e = 1) {
    var i, n;
    if (this._isDestroyed || this.ensureDevice(() => this.start(e)) || !this.config.enableSimulation || !this.data.pointsNumber) return;
    const t = this.store.isSimulationRunning;
    this.store.isSimulationRunning = !0, this.store.simulationProgress = 0, this.store.alpha = e, t || (n = (i = this.config).onSimulationStart) == null || n.call(i);
  }
  /**
   * Stop the simulation and reset its state. Use `start()` to begin a new cycle.
   */
  stop() {
    var t, i;
    if (this._isDestroyed || this.ensureDevice(() => this.stop())) return;
    const e = this.store.isSimulationRunning || this.store.alpha > 0 || this.store.simulationProgress > 0;
    this.store.isSimulationRunning = !1, this.store.simulationProgress = 0, this.store.alpha = 0, e && ((i = (t = this.config).onSimulationEnd) == null || i.call(t));
  }
  /**
   * Pause the simulation, preserving its state (progress, alpha).
   * Resume with `unpause()`.
   */
  pause() {
    var e, t;
    this._isDestroyed || this.ensureDevice(() => this.pause()) || this.store.isSimulationRunning && (this.store.isSimulationRunning = !1, (t = (e = this.config).onSimulationPause) == null || t.call(e));
  }
  /**
   * Resume a paused simulation.
   */
  unpause() {
    var e, t;
    this._isDestroyed || this.ensureDevice(() => this.unpause()) || this.config.enableSimulation && (this.store.isSimulationRunning || (this.store.isSimulationRunning = !0, (t = (e = this.config).onSimulationUnpause) == null || t.call(e)));
  }
  /**
   * Run one simulation step. Works even when the simulation is paused.
   * When the alpha decays below the floor, ends the simulation and fires
   * `onSimulationEnd` — a standalone simulation has no render loop to do it.
   */
  step() {
    this._isDestroyed || this.ensureDevice(() => this.step()) || this.config.enableSimulation && this.store.pointsTextureSize && (this.runSimulationStep(!0), this.store.alpha < he && this.store.isSimulationRunning && this.end());
  }
  /**
   * Get current X and Y coordinates of the points. Synchronous GPU read —
   * see `Graph.getPointPositions` for the full contract and the async variant.
   */
  getPointPositions(e) {
    return this.getPointPositionsArray(void 0, e);
  }
  /**
   * Get current point positions as a `Float32Array` in `[x0, y0, x1, y1, …]`
   * order. See `Graph.getPointPositionsArray`.
   * @param out - Optional destination array, reused when large enough.
   */
  getPointPositionsArray(e, t) {
    if (this._isDestroyed || !this._device || !this.points) return new Float32Array(0);
    if (this.data.pointsNumber === void 0 || !this.points.currentPositionFbo) return new Float32Array(0);
    const i = N(this._device, this.points.currentPositionFbo);
    return this.composePointPositions(i, e, (t == null ? void 0 : t.dimensions) ?? 2);
  }
  /**
   * Asynchronous variant of `getPointPositionsArray()`: the pixel copy runs on
   * the GPU timeline and the promise resolves when it completes — no CPU stall.
   * Returns an empty array if point data is replaced before the snapshot completes.
   * @param out - Optional destination array, as in `getPointPositionsArray()`.
   */
  async getPointPositionsAsync(e, t) {
    if (this._isDestroyed || !this._device || !this.points) return new Float32Array(0);
    if (this.data.pointsNumber === void 0) return new Float32Array(0);
    const i = this.points.pointListVersion, n = await this.points.readPositionPixelsAsync();
    return !n || this._isDestroyed || i !== this.points.pointListVersion ? new Float32Array(0) : this.composePointPositions(n, e, (t == null ? void 0 : t.dimensions) ?? 2);
  }
  /**
   * Get a read-only view of the GPU position texture. See `PointPositionTexture`
   * for the texel layout and the ping-pong/version contract.
   * @returns The texture view, or `undefined` before the first `applyData()` call.
   */
  getPointPositionTexture() {
    if (this._isDestroyed || !this.points) return;
    const e = this.points.currentPositionTexture;
    if (!(!e || e.destroyed || !this.store.pointsTextureSize))
      return {
        texture: e,
        pointCount: this.data.pointsNumber ?? 0,
        textureSize: this.store.pointsTextureSize,
        version: this.points.positionVersion
      };
  }
  /**
   * Follows the given points and returns their tracker — see `PointTracker` for what it
   * reports. Every call returns a new tracker with its own set, so several parts of an
   * application can follow different points. Works before data arrives and before the
   * device is ready.
   * @param indices The point indices to follow.
   */
  trackPoints(e) {
    const t = new Qn(e);
    if (this._isDestroyed)
      return t.destroy(), t;
    const i = () => {
      var n;
      (n = this.points) == null || n.addTracker(t);
    };
    return this.ensureDevice(i) || i(), t;
  }
  /**
   * Get current X and Y coordinates of the clusters.
   * @param options Use `{ nonBlocking: true }` to take the latest positions the GPU has handed
   * back without stalling for the current ones.
   * @returns Array of cluster positions in `[x0, y0, x1, y1, ...]` order. Do not mutate the returned array.
   */
  getClusterPositions(e) {
    if (this._isDestroyed || !this._device || !this.clusters) return [];
    if (this.data.pointClusters === void 0 || this.clusters.clusterCount === void 0) return [];
    const t = this.clusters;
    return this.withExternalDeviceState(() => {
      var n;
      e != null && e.nonBlocking && t.resolveCentroidReadback();
      const i = t.getCentroidPositions((e == null ? void 0 : e.dimensions) ?? 2, e == null ? void 0 : e.nonBlocking);
      return e != null && e.nonBlocking && t.needsCentroidReadback && !(((n = this.requestTick) == null ? void 0 : n.call(this)) ?? !1) && t.requestCentroidReadback(), i;
    });
  }
  /**
   * Collects the non-blocking copies that have landed — tracked positions and cluster
   * centroids. `Graph` calls it first in a frame, before the frame queues GPU work.
   * Without frames, the reads collect for themselves. @internal
   */
  collectReadbacks() {
    var e, t;
    (e = this.points) == null || e.resolveTrackedPositionsReadback(), (t = this.clusters) == null || t.resolveCentroidReadback();
  }
  /**
   * Issues the non-blocking copies reads asked for. `Graph` calls it last in a frame,
   * after the frame's last position write, so a copy holds the newest positions.
   * Without frames, the reads issue for themselves. @internal
   */
  issueReadbacks() {
    var e, t;
    (e = this.points) == null || e.requestTrackedPositionsReadback(), (t = this.clusters) == null || t.requestCentroidReadback();
  }
  /**
   * Destroy the simulation and release its GPU resources. An externally
   * supplied device is left untouched.
   */
  destroy() {
    var e, t, i;
    this._isDestroyed || (this._isDestroyed = !0, this.isReady = !1, (e = this.points) == null || e.destroy(), (t = this.clusters) == null || t.destroy(), this.destroySimulationModules(), this._device && this.shouldDestroyDevice && (this._device.beginRenderPass({
      clearColor: this.store.backgroundColor,
      clearDepth: 1,
      clearStencil: 0
    }).end(), this._device.submit(), (i = this._device.canvasContext) == null || i.destroy(), this._device.destroy()));
  }
  /**
   * Recomputes the data-texture sizes from the current point/link counts.
   * @internal
   */
  updateTextureSizes() {
    this.store.pointsTextureSize = Math.ceil(Math.sqrt(this.data.pointsNumber ?? 0)), this.store.linksTextureSize = Math.ceil(Math.sqrt(this.data.linksNumber ?? 0));
  }
  /**
   * Uploads every pending simulation-side data change to the GPU: positions,
   * sizes, and the per-force resources. The rendering channels (colors, shapes,
   * link buffers, …) are `Graph`'s side of `create()`.
   * @returns Whether point positions were re-uploaded — position-derived render
   * resources (the link index buffer) must be invalidated when they were.
   * @internal
   */
  applyDataUpdates() {
    var t, i, n, s, o, r;
    const e = this.isPointPositionsUpdateNeeded;
    return this.points ? (this.config.enableSimulation && this.points.ensureSimulationResources(), this.isPointPositionsUpdateNeeded && this.points.updatePositions(), this.isPointSizeUpdateNeeded && this.points.updateSize(), (this.isForceManyBodyUpdateNeeded || this.isForceAttractorUpdateNeeded) && ((t = this.forceAttractor) == null || t.create()), this.isForceAttractorUpdateNeeded = !1, this.isForceManyBodyUpdateNeeded && ((i = this.forceManyBody) == null || i.create()), (this.isForceManyBodyUpdateNeeded || this.isPointSizeUpdateNeeded) && (this.isForceCollisionReady = !1), this.isForceLinkUpdateNeeded && ((n = this.forceLinkIncoming) == null || n.create(qe.INCOMING), (s = this.forceLinkOutgoing) == null || s.create(qe.OUTGOING)), this.isForceCenterUpdateNeeded && ((o = this.forceCenter) == null || o.create()), this.isPointClusterUpdateNeeded && ((r = this.clusters) == null || r.create()), this.isPointPositionsUpdateNeeded = !1, this.isPointSizeUpdateNeeded = !1, this.isForceManyBodyUpdateNeeded = !1, this.isForceLinkUpdateNeeded = !1, this.isForceCenterUpdateNeeded = !1, this.isPointClusterUpdateNeeded = !1, { positionsUpdated: e }) : { positionsUpdated: !1 };
  }
  /**
   * (Re)initializes the simulation-side GPU programs (points, forces, clusters).
   * @internal
   */
  initPrograms() {
    var e, t, i, n, s, o;
    this._isDestroyed || !this.points || !this.clusters || (this.points.initPrograms(), (e = this.forceAttractor) == null || e.initPrograms(), (t = this.forceGravity) == null || t.initPrograms(), (i = this.forceManyBody) == null || i.initPrograms(), (n = this.forceCenter) == null || n.initPrograms(), (s = this.forceLinkIncoming) == null || s.initPrograms(), (o = this.forceLinkOutgoing) == null || o.initPrograms(), this.clusters.initPrograms());
  }
  /**
   * Runs one step of the simulation (forces, position updates, alpha decay).
   *
   * @param forceExecution - If `true`, runs even while the simulation is paused
   *   (the `step()` semantics); if `false`, respects `isSimulationRunning`.
   * @param options - Interaction context a composing `Graph` threads in.
   * @returns Whether the force passes ran — the caller invalidates
   *   position-derived state (picking buffers) when they did.
   * @internal
   */
  runSimulationStep(e = !1, t) {
    return this.config.enableSimulation ? this.withExternalDeviceState(() => this.runStepPasses(e, t)) : !1;
  }
  /**
   * Ends the simulation: stops it, sets progress to 1, and fires
   * `onSimulationEnd`. Called when the alpha decays below the floor.
   * @internal
   */
  end() {
    var e, t;
    this.store.isSimulationRunning = !1, this.store.simulationProgress = 1, (t = (e = this.config).onSimulationEnd) == null || t.call(e);
  }
  /**
   * Runs `work` under the ambient GL state the simulation's offscreen passes
   * assume, and on an **externally supplied** device hands the host its own
   * state back afterwards.
   *
   * luma applies only the pipeline `parameters` a Model declares; everything
   * else is inherited from the context's current state. Every model declares its
   * blend, depth, stencil, cull and winding state (`BASE_PIPELINE_PARAMETERS`).
   * The scissor
   * test and the colour mask have no pipeline parameter: an internally created device keeps
   * the WebGL defaults, but an external device arrives mid-frame carrying the
   * host's, and a scissor rectangle or a masked channel would clip or drop a
   * pass's writes. This resets them, and blend and depth as well, for the
   * passes that run inside `work`. The host depends on its own state in turn:
   * deck.gl enables blending and depth testing once, when it creates the
   * device, and its layers declare neither. luma's state tracker records
   * whatever the reset and the passes change and restores it when `work`
   * returns. Callbacks that run inside `work` (`onSimulationTick`, hover
   * events fired from a frame) see cosmos's state, and GL state they set
   * through luma is undone with it. A draw made on the device from such a
   * callback is painted with blending off; the restore puts the state back,
   * not those pixels. Request the draw and make it after the callback
   * returns, as deck's own frame does.
   * @internal
   */
  withExternalDeviceState(e) {
    const t = this._device;
    if (this.shouldDestroyDevice || !t) return e();
    const i = t.gl, n = i ? ri.get(i) : void 0, s = (n == null ? void 0 : n.stateStack.length) ?? 0;
    try {
      return t.withParametersWebGL({
        blend: !1,
        depthTest: !1,
        depthMask: !0,
        scissorTest: !1,
        stencilTest: !1,
        cull: !1,
        colorMask: [!0, !0, !0, !0],
        nocatch: !0
      }, e);
    } finally {
      if (n) for (; n.stateStack.length > s; ) n.pop();
    }
  }
  /**
   * (Re)creates the force modules after `enableSimulation` turns on.
   * @internal
   */
  ensureSimulationModules() {
    !this._device || !this.points || (this.forceAttractor || (this.forceAttractor = new $i(this._device, this.config, this.store, this.data, this.points)), this.forceGravity || (this.forceGravity = new Ji(this._device, this.config, this.store, this.data, this.points)), this.forceCenter || (this.forceCenter = new Vi(this._device, this.config, this.store, this.data, this.points)), this.forceManyBody || (this.forceManyBody = new Fn(this._device, this.config, this.store, this.data, this.points)), this.forceLinkIncoming || (this.forceLinkIncoming = new ht(this._device, this.config, this.store, this.data, this.points)), this.forceLinkOutgoing || (this.forceLinkOutgoing = new ht(this._device, this.config, this.store, this.data, this.points)), this.forceCollision || (this.forceCollision = new Yi(this._device, this.config, this.store, this.data, this.points)));
  }
  /**
   * Destroys the force modules and the points' simulation-only resources after
   * `enableSimulation` turns off.
   * @internal
   */
  destroySimulationModules() {
    var e, t, i, n, s, o, r, a;
    (e = this.forceAttractor) == null || e.destroy(), this.forceAttractor = void 0, (t = this.forceGravity) == null || t.destroy(), this.forceGravity = void 0, (i = this.forceCenter) == null || i.destroy(), this.forceCenter = void 0, (n = this.forceManyBody) == null || n.destroy(), this.forceManyBody = void 0, (s = this.forceLinkIncoming) == null || s.destroy(), this.forceLinkIncoming = void 0, (o = this.forceLinkOutgoing) == null || o.destroy(), this.forceLinkOutgoing = void 0, (r = this.forceCollision) == null || r.destroy(), this.forceCollision = void 0, this.isForceCollisionReady = !1, (a = this.points) == null || a.destroySimulationResources();
  }
  /** Marks every per-force GPU resource for a rebuild on the next data apply. @internal */
  markPointPositionsDirty() {
    this.isPointPositionsUpdateNeeded = !0, this.isPointSizeUpdateNeeded = !0, this.isPointClusterUpdateNeeded = !0, this.markForcesDirty();
  }
  setSpaceDimensions(e) {
    var t;
    this.store.spaceDimensions !== e && (this.store.spaceDimensions = e, this.isForceCollisionReady = !1, (t = this.forceManyBody) == null || t.create(), this.initPrograms());
  }
  markForcesDirty() {
    this.isForceAttractorUpdateNeeded = !0, this.isForceManyBodyUpdateNeeded = !0, this.isForceLinkUpdateNeeded = !0, this.isForceCenterUpdateNeeded = !0;
  }
  /** Invalidates the lazily built collision-force resources. @internal */
  invalidateCollisionResources() {
    this.isForceCollisionReady = !1;
  }
  /** The passes of one simulation step, under the ambient GL state `runSimulationStep` set. */
  runStepPasses(e, t) {
    var a, l, c, d, u, f, p, m, g, v, x, k, b, I, A, w, R, _, O, V, K, $, ne, se, H, ue, fe, pe, me, ge, ve, le;
    const { config: { simulationGravity: i, simulationCenter: n, simulationCollision: s }, store: { isSimulationRunning: o } } = this, r = e || o && !(t != null && t.blockedByInteraction);
    if (r) {
      s && !this.isForceCollisionReady && ((a = this.forceCollision) == null || a.create(), (l = this.forceCollision) == null || l.initPrograms(), this.isForceCollisionReady = !0);
      const Ke = s ? (c = this.forceCollision) == null ? void 0 : c.resolvedSizeTexture : void 0;
      if (i && ((d = this.points) == null || d.swapFbo(), (u = this.forceGravity) == null || u.run(), (f = this.points) == null || f.updatePosition()), n && ((p = this.points) == null || p.swapFbo(), (m = this.forceCenter) == null || m.run(), (g = this.points) == null || g.updatePosition()), (v = this.points) == null || v.swapFbo(), (x = this.forceManyBody) == null || x.run(), (k = this.points) == null || k.updatePosition(), this.store.linksTextureSize && ((b = this.points) == null || b.swapFbo(), (I = this.forceLinkIncoming) == null || I.run(Ke), (A = this.points) == null || A.updatePosition(), (w = this.points) == null || w.swapFbo(), (R = this.forceLinkOutgoing) == null || R.run(Ke), (_ = this.points) == null || _.updatePosition()), (this.data.pointClusters || this.data.clusterPositions) && ((O = this.points) == null || O.swapFbo(), (V = this.clusters) == null || V.run(), (K = this.points) == null || K.updatePosition()), this.config.simulationAttractor && (($ = this.forceAttractor) != null && $.isActive) && ((ne = this.points) == null || ne.swapFbo(), this.forceAttractor.run(), (se = this.points) == null || se.updatePosition()), s) {
        const Mt = Number.isFinite(this.config.simulationCollisionIterations) ? Math.max(1, Math.round(this.config.simulationCollisionIterations)) : 1;
        for (let $e = 0; $e < Mt; $e++)
          (H = this.points) == null || H.swapFbo(), (ue = this.forceCollision) == null || ue.run(), (fe = this.points) == null || fe.updatePosition(1);
      }
      this.store.alpha += this.store.addAlpha(this.config.simulationDecay), this.points && (this.points.stepVersion += 1), this.store.simulationProgress = Math.sqrt(Math.min(1, he / this.store.alpha)), (ve = (ge = this.config).onSimulationTick) == null || ve.call(
        ge,
        this.store.alpha,
        (pe = this.store.hoveredPoint) == null ? void 0 : pe.index,
        (me = this.store.hoveredPoint) == null ? void 0 : me.position
      );
    }
    return (le = this.points) == null || le.trackPoints(), r;
  }
  /**
   * Applies `enableSimulation` lifecycle changes for standalone instances.
   * (`Graph` orchestrates its own version, interleaving transition teardown
   * and render-side rebuilds.)
   */
  applyEnableSimulationConfigChange(e) {
    var i, n, s, o, r;
    if (e.enableSimulation === this.config.enableSimulation) return;
    if (this.config.enableSimulation) {
      this.ensureSimulationModules(), (i = this.points) == null || i.ensureSimulationResources(), this.markForcesDirty(), this.update(1), this.store.simulationProgress = 0, this.store.alpha = 1, this.store.isSimulationRunning = !0, (s = (n = this.config).onSimulationStart) == null || s.call(n);
      return;
    }
    const t = this.store.isSimulationRunning || this.store.alpha > 0 || this.store.simulationProgress > 0;
    this.store.isSimulationRunning = !1, this.store.alpha = 0, this.store.simulationProgress = 0, t && ((r = (o = this.config).onSimulationEnd) == null || r.call(o)), this.destroySimulationModules();
  }
  /**
   * Uploads pending data and re-initializes programs.
   * @param simulationAlpha - Optional alpha value to set. If not provided, keeps current alpha.
   */
  update(e = this.store.alpha) {
    this.data.update(), this.updateTextureSizes(), this.applyDataUpdates(), this.initPrograms(), this.store.alpha = e;
  }
  /**
   * Ensures device is initialized before executing a method.
   * If device is not ready, queues the method to run after initialization.
   * @param callback - Function to execute once device is ready
   * @returns true if device was not ready and operation was queued, false if device is ready
   */
  ensureDevice(e) {
    return this.isReady ? !1 : (this.ready.then(() => {
      this._isDestroyed || e();
    }).catch((t) => {
      console.error("Device initialization failed", t);
    }), !0);
  }
  /**
   * Internal device creation method: a WebGL 2 device on a detached canvas —
   * the simulation never renders to the screen.
   */
  async createDevice(e) {
    return await ni.createDevice({
      type: "webgl",
      adapters: [ai],
      webgl: {
        // Point and link edges are anti-aliased analytically in the shaders;
        // multisampling the default framebuffer would only add fill cost.
        antialias: !1
      },
      onResize: () => {
        var t;
        (t = this.requestTick) == null || t.call(this);
      },
      createCanvasContext: {
        canvas: e,
        // Provide existing canvas
        useDevicePixels: this.config.pixelRatio,
        // Use config pixelRatio value
        autoResize: !0,
        width: void 0,
        height: void 0
      }
    });
  }
  /**
   * Maps raw RGBA position texels (`[x, y, index, z]` per point) to the
   * public `[x, y]` pair layout, resolving absent points to NaN: the texture keeps
   * a removed point's frozen last coordinate (the exit fade renders from it), which
   * must not read back as a live position.
   */
  composePointPositions(e, t, i = 2) {
    const n = this.data.pointsNumber ?? 0, s = t && t.length >= n * i ? t : new Float32Array(n * i);
    for (let o = 0; o < n; o++) {
      const r = this.data.isPointAbsent(o);
      s[o * i] = r ? NaN : e[o * 4], s[o * i + 1] = r ? NaN : e[o * 4 + 1], i === 3 && (s[o * i + 2] = r ? NaN : e[o * 4 + 3]);
    }
    return s;
  }
}
const es = 500, Ct = 10, Nt = (h) => (!h.ctrlKey || h.type === "wheel") && !h.button, ts = (h) => Nt(h) && h.type !== "touchend" && (h.touches === void 0 || h.touches.length < 2), is = ([h, e], t) => {
  let i = !1;
  for (let n = 0, s = t.length - 1; n < t.length; s = n, n += 1) {
    const [o, r] = t[n], [a, l] = t[s];
    r > e != l > e && h < (a - o) * (e - r) / (l - r) + o && (i = !i);
  }
  return i;
};
class Ss {
  /**
   * Create a new Graph instance.
   * @param div - Container for the graph canvas, or null for host-controlled rendering without DOM or input handlers.
   * @param config - Optional configuration. Unset properties use default values.
   */
  constructor(e, t, i) {
    this.config = je(), this.isReady = !1, this._instanceId = gi(), this.requestAnimationFrameId = 0, this.readbackWaitTimeoutId = 0, this.readbackWaitStartedAt = 0, this._isSceneRenderNeeded = !0, this._longPressStartX = 0, this._longPressStartY = 0, this._shouldSuppressNextClick = !1, this._isCameraInitialized = !1, this._findHoveredItemExecutionCount = 0, this._isPointerOnCanvas = !1, this._lastMouseX = 0, this._lastMouseY = 0, this._lastCheckedMouseX = 0, this._lastCheckedMouseY = 0, this._shouldForceHoverDetection = !1, this._lastPickingMatrix = [], this._isFirstRenderAfterInit = !0, this.isPointColorUpdateNeeded = !1, this.isPointStrokeColorUpdateNeeded = !1, this.isPointRingColorUpdateNeeded = !1, this.isPointStrokeWidthUpdateNeeded = !1, this.isPointShapeUpdateNeeded = !1, this.isPointImageIndicesUpdateNeeded = !1, this.isLinksUpdateNeeded = !1, this.isLinkColorUpdateNeeded = !1, this.isLinkWidthUpdateNeeded = !1, this.isLinkArrowUpdateNeeded = !1, this.isLinkStyleUpdateNeeded = !1, this.isPointImageSizesUpdateNeeded = !1, this._isDestroyed = !1, this.isHeadless = !e, t && ke(this.config, t);
    const n = this.config.simulationRepulsionSamples;
    if (n !== void 0 && (!Number.isSafeInteger(n) || n <= 0))
      throw new RangeError("simulationRepulsionSamples must be a positive integer");
    this.simulation = new Jn(void 0, i, this.config), this.store = this.simulation.store, this.graph = this.simulation.data, this.zoomInstance = new Ui(this.store, this.config), this.transition = new Pi(this.config), this.dragInstance = new _i(this.store, this.config, this.transition), this.camera = new Ni(this.store, this.config), this.hasResizeWakeup = !i && typeof ResizeObserver < "u", this.shouldDestroyDevice = this.simulation.ownsDevice, this.simulation.requestTick = () => this.isHeadless || !this.config.enableRenderLoop ? !1 : (this.requestRender(!1), !0), this.deviceInitPromise = this.simulation.ready.then(() => this.simulation.device);
    const s = this.deviceInitPromise.then(async (o) => {
      if (this._isDestroyed) return o;
      if (this.device = o, !this.isHeadless) {
        const r = this.validateDevice(o);
        i && r.setProps({ useDevicePixels: this.config.pixelRatio }), this.store.div = e;
        const a = r.canvas;
        if (a.parentNode !== this.store.div && (a.parentNode && a.parentNode.removeChild(a), this.store.div.appendChild(a)), this.addAttribution(), a.style.width = "100%", a.style.height = "100%", this.canvas = a, this.updateCanvasTouchAction(), await Promise.race([
          r.initialized,
          new Promise((d) => {
            setTimeout(d, 500);
          })
        ]), this._isDestroyed) return o;
        this.camera.onUpdate = () => {
          var d, u;
          this.requestRender(), (u = (d = this.config).on3DCameraUpdate) == null || u.call(d);
        };
        const l = this.canvas.clientWidth, c = this.canvas.clientHeight;
        this.store.adjustSpaceSize(this.config.spaceSize), this.store.setWebGLMaxTextureSize(this.device.limits.maxTextureDimension2D), this.store.updateScreenSize(l, c), this.store.is3D && this.camera.setViewport(l, c), this.canvasD3Selection = X(this.canvas).on("pointerenter.cosmos", (d) => {
          d.isPrimary && (this._isPointerOnCanvas = !0, this._lastMouseX = d.clientX, this._lastMouseY = d.clientY, this.requestRender(!1));
        }).on("pointermove.cosmos", (d) => {
          var u, f, p, m;
          if (d.isPrimary) {
            if (this._isPointerOnCanvas = !0, this._lastMouseX = d.clientX, this._lastMouseY = d.clientY, this.currentEvent = d, this.updateMousePosition(d), this._longPressTimerId !== void 0) {
              const g = Math.abs(d.clientX - this._longPressStartX), v = Math.abs(d.clientY - this._longPressStartY);
              (g > Ct || v > Ct) && this.cancelLongPress();
            }
            (m = (p = this.config).onMouseMove) == null || m.call(
              p,
              (u = this.store.hoveredPoint) == null ? void 0 : u.index,
              (f = this.store.hoveredPoint) == null ? void 0 : f.position,
              this.currentEvent
            ), this.requestRender(!1);
          }
        }).on("pointerleave.cosmos pointercancel.cosmos", (d) => {
          d.isPrimary && (this.cancelLongPress(), this._isPointerOnCanvas = !1, d.pointerType === "mouse" && (this.currentEvent = d, this.store.hoveredPoint !== void 0 && this.config.onPointMouseOut && this.config.onPointMouseOut(d), this.store.hoveredLinkIndex !== void 0 && this.config.onLinkMouseOut && this.config.onLinkMouseOut(d), this.store.hoveredPoint = void 0, this.store.hoveredLinkIndex = void 0, this.lines && (this.lines.isLinkIndexBufferStale = !0), this.updateCanvasCursor(), this.requestRender()));
        }).on("pointerdown.cosmos", (d) => {
          d.isPrimary && (this.currentEvent = d, this._shouldSuppressNextClick = !1, this._lastMouseX = d.clientX, this._lastMouseY = d.clientY, this.updateMousePosition(d), this.findHoveredItem(!0), this.requestRender(), d.pointerType !== "mouse" && (this._longPressStartX = d.clientX, this._longPressStartY = d.clientY, this.cancelLongPress(), this._longPressTimerId = window.setTimeout(() => {
            this._longPressTimerId = void 0, !this._isDestroyed && (this.findHoveredItem(!0), this.requestRender(), this._shouldSuppressNextClick = !0, this.fireContextMenu(d));
          }, es)));
        }).on("pointerup.cosmos", (d) => {
          d.isPrimary && this.cancelLongPress();
        }).on("click.cosmos", this.onClick.bind(this)).on("contextmenu.cosmos", this.onContextMenu.bind(this)), this.camera.canvasSelection = this.canvasD3Selection, X(document).on(`keydown.cosmos-${this._instanceId}`, (d) => {
          d.code === "Space" && (this.store.isSpaceKeyPressed = !0);
        }).on(`keyup.cosmos-${this._instanceId}`, (d) => {
          d.code === "Space" && (this.store.isSpaceKeyPressed = !1);
        }), this.zoomInstance.behavior.on("start.detect", (d) => {
          d.sourceEvent && this.cancelPendingFitViewOnInit(), this.currentEvent = d, this.requestRender();
        }).on("zoom.detect", (d) => {
          !!d.sourceEvent && this.updateMousePosition(d.sourceEvent), this.currentEvent = d, this.requestRender();
        }).on("end.detect", (d) => {
          this.currentEvent = d, this._shouldForceHoverDetection = !0, this.requestRender();
        }), this.camera.behavior.on("start.detect", (d) => {
          d.sourceEvent && this.cancelPendingFitViewOnInit(), this.currentEvent = d, this.requestRender();
        }).on("zoom.detect", (d) => {
          this.currentEvent = d, this.requestRender();
        }).on("end.detect", (d) => {
          this.currentEvent = d, this._shouldForceHoverDetection = !0, this.requestRender();
        }), this.dragInstance.behavior.on("start.detect", (d) => {
          this.currentEvent = d, this.dragInstance.isActive && this.reheatSimulationOnDragStart(), this.updateCanvasCursor(), this.requestRender();
        }).on("drag.detect", (d) => {
          this.dragInstance.isActive && this.updateMousePosition(d), this.currentEvent = d, this.requestRender();
        }).on("end.detect", (d) => {
          this.currentEvent = d, this.updateCanvasCursor(), this.requestRender();
        }), this.updateZoomDragBehaviors(), this.store.is3D || this.setZoomLevel(this.config.initialZoomLevel ?? 1);
      }
      return this.store.maxPointSize = Oe(o, this.config.pixelRatio), this.store.isSimulationRunning = this.config.enableSimulation, this.points = this.simulation.points, this.points && !this.isHeadless && (this.points.transition = this.transition), this.lines = new Bi(o, this.config, this.store, this.graph, this.points), this.store.backgroundColor = q(this.config.backgroundColor), this.store.setHoveredPointRingColor(this.config.hoveredPointRingColor), this.store.setFocusedPointRingColor(this.config.focusedPointRingColor), this.config.focusedPointIndex !== void 0 && this.store.setFocusedPoint(this.config.focusedPointIndex), this.store.setGreyoutPointColor(this.config.pointGreyoutColor), this.store.setOutlinedPointRingColor(this.config.outlinedPointRingColor), this.store.setPointDefaultStrokeColor(this.config.pointDefaultStrokeColor), this.store.setHighlightedPointSet(this.config.highlightedPointIndices, this.graph.pointsNumber ?? 0), this.store.setOutlinedPointSet(this.config.outlinedPointIndices, this.graph.pointsNumber ?? 0), this.store.setHoveredLinkColor(this.config.hoveredLinkColor), this.store.updateLinkHoveringEnabled(this.config), !this.isHeadless && this.config.showFPSMonitor && (this.fpsMonitor = new it(this.canvas, this.store.div)), this.config.randomSeed !== void 0 && this.store.addRandomSeed(this.config.randomSeed), this.isReady = !0, o;
    }).catch((o) => {
      throw this.device = void 0, this.isReady = !1, console.error("Device initialization failed:", o), o;
    });
    this.ready = s.then(() => {
    });
  }
  /**
   * Returns the current simulation progress
   */
  get progress() {
    return this._isDestroyed ? 0 : this.store.simulationProgress;
  }
  /**
   * A value that gives information about the running simulation status.
   */
  get isSimulationRunning() {
    return this._isDestroyed ? !1 : this.store.isSimulationRunning;
  }
  /**
   * The maximum point size.
   * This value is the maximum size of the `gl.POINTS` primitive that WebGL can render on the user's hardware.
   */
  get maxPointSize() {
    return this._isDestroyed ? 0 : this.store.maxPointSize;
  }
  /**
   * Whether the instance is currently rendering in 3D mode
   * (`spaceDimensions: 3`).
   */
  get is3D() {
    return this.store.is3D;
  }
  /**
   * Apply a new configuration. Changes take effect immediately.
   *
   * **Important:** Every call fully resets the configuration to defaults first,
   * then applies the provided values on top. Properties not included in `config`
   * will revert to their default values — they are not preserved from the previous call.
   *
   * @param config - Configuration object. Only include the properties you want to set.
   */
  setConfig(e) {
    if (this._isDestroyed || this.ensureDevice(() => this.setConfig(e))) return;
    const t = { ...this.config };
    Ci(this.config), ke(this.config, e), e.spaceDimensions === void 0 && (this.config.spaceDimensions = t.spaceDimensions), this.preserveInitOnlyFields(t), this.updateStateFromConfig(t);
  }
  /**
   * Partially updates the graph configuration. Only the provided properties
   * will be changed; all other properties retain their current values.
   *
   * Properties set to `undefined` will be reset to their default values.
   *
   * @param config - A partial configuration object with the properties to update.
   */
  setConfigPartial(e) {
    if (this._isDestroyed || this.ensureDevice(() => this.setConfigPartial(e))) return;
    const t = { ...this.config };
    ke(this.config, e, !0), this.preserveInitOnlyFields(t), this.updateStateFromConfig(t);
  }
  /**
   * Sets the positions for the graph points.
   *
   * The data dimensionality is independent of the rendering mode — control the
   * view with the `spaceDimensions` configuration property. 2D positions viewed
   * in 3D lie in the `z = 0` plane; 3D positions viewed in 2D are projected
   * top-down (their z is preserved).
   *
   * @param {Float32Array} pointPositions - A Float32Array of point coordinates:
   * `[x1, y1, x2, y2, ...]` with `options.dimensions: 2` (default), or
   * `[x1, y1, z1, x2, y2, z2, ...]` with `options.dimensions: 3`.
   * @param {Object} [options] - Options object:
   *   - `dimensions` (2 | 3): Coordinates per point in `pointPositions` (`2` by default).
   *   - `dontRescale` (boolean): For this call only, don't rescale the points into the
   *     `[0, spaceSize]` space. When `false`/`undefined`, `config.rescalePositions` decides.
   * @note If `transitionDuration > 0` and the simulation is running, the simulation is automatically
   * paused for the transition and remains paused afterwards. Call `unpause()` to resume it.
   * When switching data from 2D to 3D, z animates from `0`.
   * @note A point whose position is `NaN` (any coordinate) is treated as **absent**: it fades out in
   * place while every other point keeps its index and on-screen position (no array compaction, no
   * slide). Set a point to `NaN` to remove it, and back to a real position to add one — both animate.
   * By default an absent point fades to nothing; pass per-point `setPointSizes` / `setPointColors` to
   * customize the exit look. Absent points are excluded from the force layout, so this is safe with
   * the simulation on or off. cosmos.gl does not auto-compact the gaps — drop them yourself and snap
   * the renumber with `render(undefined, 0)`.
   */
  setPointPositions(e, t) {
    if (this._isDestroyed || this.ensureDevice(() => this.setPointPositions(e, t))) return;
    const { dimensions: i = 2, dontRescale: n } = t ?? {};
    let s = e;
    s.length % i !== 0 && (console.warn(`cosmos.gl: \`setPointPositions\` expects ${i} coordinates per point; truncating the incomplete trailing point`), s = s.subarray(0, s.length - s.length % i)), this.graph.inputPointPositions = s, this.graph.inputPointDimensions = i, this.points.shouldSkipRescale = n, this.markPointPositionsDirty(), this.isPointStrokeColorUpdateNeeded = !0, this.isPointStrokeWidthUpdateNeeded = !0;
  }
  /**
   * Sets the colors for the graph points.
   *
   * @param {Float32Array} pointColors - A Float32Array representing the colors of points in the format [r1, g1, b1, a1, r2, g2, b2, a2, ..., rn, gn, bn, an],
   * where each color is represented in RGBA format.
   * Example: `new Float32Array([1, 0, 0, 1, 0, 1, 0, 1])` sets the first point to red and the second point to green.
   * @note A `NaN` channel resolves to the config default for a normal point, or to the exit default
   * (transparent) for an **absent** point (one whose position is `NaN`) — letting you control how a
   * removed point fades out (see `setPointPositions`).
  */
  setPointColors(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointColors(e)) || (this.graph.inputPointColors = e, this.isPointColorUpdateNeeded = !0, this.transition.queue(F.PointColors));
  }
  /**
   * Gets the current colors of the graph points, as rendered: `NaN` channels are
   * resolved to the config default (or the exit default for an absent point).
   * Returns a **new** Float32Array (a snapshot — safe to mutate, computed on each call).
   *
   * @returns {Float32Array} A Float32Array representing the colors of points in the format [r1, g1, b1, a1, r2, g2, b2, a2, ..., rn, gn, bn, an],
   * where each color is in RGBA format. Returns an empty Float32Array if no point colors are set.
   */
  getPointColors() {
    if (this._isDestroyed) return new Float32Array();
    if (this.graph.pointColors === void 0 || this.graph.pointsNumber === void 0) return new Float32Array();
    const e = new Float32Array(this.graph.pointsNumber * 4);
    for (let t = 0; t < this.graph.pointsNumber; t++)
      for (let i = 0; i < 4; i++)
        e[t * 4 + i] = this.graph.getResolvedPointColorChannel(t, i);
    return e;
  }
  /** Per-point soft position targets. NaN coordinates disable a target; arrays apply on the next data update. */
  setPointAttractors(e, t) {
    this._isDestroyed || this.ensureDevice(() => this.setPointAttractors(e, t)) || this.simulation.setPointAttractors(e, t);
  }
  /** Per-point attraction coefficients. Missing or NaN values use 1. */
  setPointAttractorStrength(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointAttractorStrength(e)) || this.simulation.setPointAttractorStrength(e);
  }
  /**
   * Sets the sizes for the graph points.
   *
   * @param {Float32Array} pointSizes - A Float32Array representing the sizes of points in the format [size1, size2, ..., sizen],
   * where `n` is the index of the point.
   * Example: `new Float32Array([10, 20, 30])` sets the first point to size 10, the second point to size 20, and the third point to size 30.
   * @note A `NaN` size resolves to the config default for a normal point, or to the exit default (`0`)
   * for an **absent** point (one whose position is `NaN`) — letting you control how a removed point
   * fades out (see `setPointPositions`).
   */
  setPointSizes(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointSizes(e)) || (this.graph.inputPointSizes = e, this.simulation.isPointSizeUpdateNeeded = !0, this.transition.queue(F.PointSizes));
  }
  /**
   * Sets outer-ring colors: RGBA in 0..1, four values per point, aligned with positions.
   * Any NaN channel falls back to `outlinedPointRingColor` for that entire point.
   * Only `outlinedPointIndices` enables rings. Call `render()` to apply without a transition.
   * An empty array or a length other than four times the point count uses the fallback everywhere.
   */
  setPointRingColors(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointRingColors(e)) || (this.graph.inputPointRingColors = e, this.isPointRingColorUpdateNeeded = !0);
  }
  /**
   * Sets per-point stroke colors — the thin band along the inside edge of each point
   * (see `pointDefaultStrokeWidth`).
   *
   * @param {Float32Array} pointStrokeColors - RGBA per point in 0..1, `[r1, g1, b1, a1, r2, g2, b2, a2, ...]`,
   * aligned to the point index space. A `NaN` channel means "use `pointDefaultStrokeColor`" for that
   * point — so a few points can carry an explicit color while the rest keep the derived shade.
   * Greyed-out points always get the derived shade of their greyed fill.
   * Example: `new Float32Array([1, 1, 1, 1, NaN, NaN, NaN, NaN])` strokes the first point white and leaves the second on the default.
   * On the next `render()` the change animates like point colors do (`transitionDuration`).
   */
  setPointStrokeColors(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointStrokeColors(e)) || (this.graph.inputPointStrokeColors = e, this.isPointStrokeColorUpdateNeeded = !0, this.transition.queue(F.PointStrokeColors));
  }
  /**
   * Sets per-point stroke widths, in CSS pixels.
   *
   * @param {Float32Array} pointStrokeWidths - One width per point, `[w1, w2, ...]`, aligned to the point index space.
   * A `NaN` means "use `pointDefaultStrokeWidth`" for that point; `0` draws no stroke. A stroke too wide for
   * the point narrows to half its shape-specific on-screen depth, preserving fill.
   * Example: `new Float32Array([2, NaN, 0])` gives the first point a 2 px stroke, keeps the default on the second, and none on the third.
   * On the next `render()` the change animates like point sizes do (`transitionDuration`).
   */
  setPointStrokeWidths(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointStrokeWidths(e)) || (this.graph.inputPointStrokeWidths = e, this.isPointStrokeWidthUpdateNeeded = !0, this.transition.queue(F.PointStrokeWidths));
  }
  /**
   * Sets the shapes for the graph points.
   *
   * @param {Float32Array} pointShapes - A Float32Array representing the shapes of points in the format [shape1, shape2, ..., shapen],
   * where `n` is the index of the point and each shape value corresponds to a PointShape enum:
   * 0 = Circle, 1 = Square, 2 = Triangle, 3 = Diamond, 4 = Pentagon, 5 = Hexagon, 6 = Star, 7 = Cross, 8 = None.
   * Example: `new Float32Array([0, 1, 2])` sets the first point to Circle, the second point to Square, and the third point to Triangle.
   * Images are rendered above shapes.
   */
  setPointShapes(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointShapes(e)) || (this.graph.inputPointShapes = e, this.isPointShapeUpdateNeeded = !0);
  }
  /**
   * Sets the images for the graph points using ImageData objects.
   * Images are rendered above shapes.
   * To use images, provide image indices via setPointImageIndices().
   *
   * @param {ImageData[]} imageDataArray - Array of ImageData objects to use as point images.
   * Example: `setImageData([imageData1, imageData2, imageData3])`
   */
  setImageData(e) {
    var t;
    this._isDestroyed || this.ensureDevice(() => this.setImageData(e)) || (this.graph.inputImageData = e, (t = this.points) == null || t.createAtlas(), this.requestRender());
  }
  /**
   * Sets which image each point should use from the images array.
   * Images are rendered above shapes.
   *
   * @param {Float32Array} imageIndices - A Float32Array representing which image each point uses in the format [index1, index2, ..., indexn],
   * where `n` is the index of the point and each value is an index into the images array provided to `setImageData`.
   * Example: `new Float32Array([0, 1, 0])` sets the first point to use image 0, second point to use image 1, third point to use image 0.
   */
  setPointImageIndices(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointImageIndices(e)) || (this.graph.inputPointImageIndices = e, this.isPointImageIndicesUpdateNeeded = !0);
  }
  /**
   * Sets the sizes for the point images.
   *
   * @param {Float32Array} imageSizes - A Float32Array representing the sizes of point images in the format [size1, size2, ..., sizen],
   * where `n` is the index of the point.
   * Example: `new Float32Array([10, 20, 30])` sets the first image to size 10, the second image to size 20, and the third image to size 30.
   */
  setPointImageSizes(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointImageSizes(e)) || (this.graph.inputPointImageSizes = e, this.isPointImageSizesUpdateNeeded = !0);
  }
  /**
   * Sets the order in which points are drawn, from back to front: a point listed later is
   * drawn on top of the points listed before it. By default points draw in index order,
   * so a higher index is drawn on top.
   *
   * @param {ArrayLike<number> | null} order - Point indices from back to front, as a `number[]`
   * or any typed array (e.g. a `Uint32Array`). The list may name only some points: they are
   * drawn on top in the listed order, and every point left out is drawn underneath them in
   * index order. An index listed more than once takes its last position; values that aren't
   * point indices are ignored. Pass `null` or `[]` to restore index order.
   * Example: `graph.setPointRenderOrder([7])` brings point 7 to the front and leaves the rest in
   * index order; `graph.setPointRenderOrder([7, 2])` draws point 2 on top and point 7 just below it.
   * @note Only the drawing order changes: point indices, the simulation and every other
   * per-point array keep their meaning. Hover and click picking, and a host's pick pass
   * (`drawToRenderPass` with `picking`), follow the render order, so the
   * point on top is the one they report. While `highlightedPointIndices` is set, highlighted points
   * still draw (and pick) above greyed-out ones; the order applies within each group. Label sampling
   * (`getSampledPoints`) follows the render order only and gives highlighted points no priority.
   * In 3D the camera depth decides what is in front; the order only breaks ties between points
   * at the same depth. The order is kept across `setPointPositions` calls and re-resolved against
   * the current point count: an index beyond it is ignored while it is out of range. The change
   * takes effect on the next `render()` call and does not animate.
   */
  setPointRenderOrder(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointRenderOrder(e)) || (this.graph.inputPointRenderOrder = e ?? void 0);
  }
  /**
   * Gets the current sizes of the graph points, as rendered: `NaN` sizes are
   * resolved to the config default (or the exit default for an absent point).
   * Returns a **new** Float32Array (a snapshot — safe to mutate, computed on each call).
   *
   * @returns {Float32Array} A Float32Array representing the sizes of points in the format [size1, size2, ..., sizen],
   * where `n` is the index of the point. Returns an empty Float32Array if no point sizes are set.
   */
  getPointSizes() {
    if (this._isDestroyed) return new Float32Array();
    if (this.graph.pointSizes === void 0 || this.graph.pointsNumber === void 0) return new Float32Array();
    const e = new Float32Array(this.graph.pointsNumber);
    for (let t = 0; t < this.graph.pointsNumber; t++)
      e[t] = this.graph.getResolvedPointSize(t);
    return e;
  }
  /**
   * Sets the links for the graph.
   *
   * @param {Float32Array} links - A Float32Array representing the links between points
   * in the format [source1, target1, source2, target2, ..., sourcen, targetn],
   * where `source` and `target` are the indices of the points being linked.
   * Example: `new Float32Array([0, 1, 1, 2])` creates a link from point 0 to point 1 and another link from point 1 to point 2.
   */
  setLinks(e) {
    if (this._isDestroyed || this.ensureDevice(() => this.setLinks(e))) return;
    let t = e;
    t.length % 2 !== 0 && (console.warn("cosmos.gl: `setLinks` expects 2 point indices per link; truncating the incomplete trailing link"), t = t.subarray(0, t.length - 1)), this.graph.inputLinks = t, this.isLinksUpdateNeeded = !0, this.isLinkColorUpdateNeeded = !0, this.isLinkWidthUpdateNeeded = !0, this.isLinkArrowUpdateNeeded = !0, this.isLinkStyleUpdateNeeded = !0, this.simulation.isForceLinkUpdateNeeded = !0;
  }
  /**
   * Sets the colors for the graph links.
   *
   * @param {Float32Array} linkColors - A Float32Array representing the colors of links in the format [r1, g1, b1, a1, r2, g2, b2, a2, ..., rn, gn, bn, an],
   * where each color is in RGBA format.
   * Example: `new Float32Array([1, 0, 0, 1, 0, 1, 0, 1])` sets the first link to red and the second link to green.
   */
  setLinkColors(e) {
    this._isDestroyed || this.ensureDevice(() => this.setLinkColors(e)) || (this.graph.inputLinkColors = e, this.isLinkColorUpdateNeeded = !0, this.transition.queue(F.LinkColors));
  }
  /**
   * Gets the current colors of the graph links.
   *
   * @returns {Float32Array} A Float32Array representing the colors of links in the format [r1, g1, b1, a1, r2, g2, b2, a2, ..., rn, gn, bn, an],
   * where each color is in RGBA format. Returns an empty Float32Array if no link colors are set.
   */
  getLinkColors() {
    return this._isDestroyed ? new Float32Array() : this.graph.linkColors ?? new Float32Array();
  }
  /**
   * Sets the widths for the graph links.
   *
   * @param {Float32Array} linkWidths - A Float32Array representing the widths of links in the format [width1, width2, ..., widthn],
   * where `n` is the index of the link.
   * Example: `new Float32Array([1, 2, 3])` sets the first link to width 1, the second link to width 2, and the third link to width 3.
   */
  setLinkWidths(e) {
    this._isDestroyed || this.ensureDevice(() => this.setLinkWidths(e)) || (this.graph.inputLinkWidths = e, this.isLinkWidthUpdateNeeded = !0, this.transition.queue(F.LinkWidths));
  }
  /**
   * Gets the current widths of the graph links.
   *
   * @returns {Float32Array} A Float32Array representing the widths of links in the format [width1, width2, ..., widthn],
   * where `n` is the index of the link. Returns an empty Float32Array if no link widths are set.
   */
  getLinkWidths() {
    return this._isDestroyed ? new Float32Array() : this.graph.linkWidths ?? new Float32Array();
  }
  /**
   * Gets a link's width by its index, as drawn: while link widths transition, it moves with them.
   *
   * @param {number} index - The index of the link.
   * @returns {number | undefined} The width, or `undefined` for an index outside the links.
   */
  getLinkWidthByIndex(e) {
    var i;
    if (this._isDestroyed) return;
    const t = (i = this.graph.linkWidths) == null ? void 0 : i[e];
    if (t !== void 0)
      return this.lines && this.transition.isActiveFor(F.LinkWidths) ? this.lines.getAnimatedWidth(e, t, this.transition.progress) : t;
  }
  /**
   * Sets the arrows for the graph links.
   *
   * @param {boolean[]} linkArrows - An array of booleans indicating whether each link should have an arrow,
   * in the format [arrow1, arrow2, ..., arrown], where `n` is the index of the link.
   * Example: `[true, false, true]` sets arrows on the first and third links, but not on the second link.
   */
  setLinkArrows(e) {
    this._isDestroyed || this.ensureDevice(() => this.setLinkArrows(e)) || (this.graph.linkArrowsBoolean = e, this.isLinkArrowUpdateNeeded = !0);
  }
  /**
   * Sets the styles (stroke patterns) for the graph links.
   *
   * @param {Float32Array} linkStyles - A Float32Array representing the style of each link in the format [style1, style2, ..., stylen],
   * where `n` is the index of the link. Each value is a `LinkStyle` enum value: `0` = Solid, `1` = Dashed, `2` = Dotted.
   * Example: `new Float32Array([0, 1, 2])` sets the first link to solid, the second to dashed, and the third to dotted.
   * Invalid values fall back to the `linkDefaultStyle` config value.
   * Dash length and gap are controlled globally via the `linkDashLength` and `linkDashGap` config options.
   */
  setLinkStyles(e) {
    this._isDestroyed || this.ensureDevice(() => this.setLinkStyles(e)) || (this.graph.inputLinkStyles = e, this.isLinkStyleUpdateNeeded = !0);
  }
  /**
   * Gets the current styles of the graph links.
   *
   * @returns {Float32Array} A Float32Array representing the style of each link in the format [style1, style2, ..., stylen],
   * where `n` is the index of the link. Returns an empty Float32Array if no link styles are set.
   */
  getLinkStyles() {
    return this._isDestroyed ? new Float32Array() : this.graph.linkStyles ?? new Float32Array();
  }
  /**
   * Sets the strength for the graph links.
   *
   * @param {Float32Array} linkStrength - A Float32Array representing the strength of each link in the format [strength1, strength2, ..., strengthn],
   * where `n` is the index of the link.
   * Example: `new Float32Array([1, 2, 3])` sets the first link to strength 1, the second link to strength 2, and the third link to strength 3.
   */
  setLinkStrength(e) {
    this._isDestroyed || this.ensureDevice(() => this.setLinkStrength(e)) || (this.graph.inputLinkStrength = e, this.simulation.isForceLinkUpdateNeeded = !0);
  }
  /**
   * Sets the point clusters for the graph.
   *
   * @param {(number | undefined)[]} pointClusters - Array of cluster indices for each point in the graph.
   *   - Index: Each index corresponds to a point.
   *   - Values: Integers starting from 0; `undefined` indicates that a point does not belong to any cluster and will not be affected by cluster forces.
   * @example
   *   `[0, 1, 0, 2, undefined, 1]` maps points to clusters: point 0 and 2 to cluster 0, point 1 to cluster 1, and point 3 to cluster 2.
   * Points 4 is unclustered.
   * @note Clusters without specified positions via `setClusterPositions` will be positioned at their centermass by default.
   */
  setPointClusters(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointClusters(e)) || (this.graph.inputPointClusters = e, this.simulation.isPointClusterUpdateNeeded = !0);
  }
  /**
   * Sets the positions of the point clusters for the graph.
   *
   * @param {(number | undefined)[]} clusterPositions - Array of cluster positions.
   *   - Every coordinate group represents a cluster position. Use `{ dimensions: 3 }` for x, y and z coordinates.
   *   - `undefined` means the cluster's position is not defined and will use centermass positioning instead.
   * @example
   *   `[10, 20, 30, 40, undefined, undefined]` places the first cluster at (10, 20) and the second at (30, 40);
   * the third cluster will be positioned at its centermass automatically.
   * @note In 3D mode, 2D positions pin only x and y; z follows the cluster's centermass.
   */
  setClusterPositions(e, t) {
    this._isDestroyed || this.ensureDevice(() => this.setClusterPositions(e, t)) || (this.graph.inputClusterPositions = e, this.graph.inputClusterPositionsDimensions = (t == null ? void 0 : t.dimensions) ?? 2, this.simulation.isPointClusterUpdateNeeded = !0);
  }
  /**
   * Sets the force strength coefficients for clustering points in the graph.
   *
   * This method allows you to customize the forces acting on individual points during the clustering process.
   * The force coefficients determine the strength of the forces applied to each point.
   *
   * @param {Float32Array} clusterStrength - A Float32Array of force strength coefficients for each point in the format [coeff1, coeff2, ..., coeffn],
   * where `n` is the index of the point.
   * Example: `new Float32Array([1, 0.4, 0.3])` sets the force coefficient for point 0 to 1, point 1 to 0.4, and point 2 to 0.3.
   */
  setPointClusterStrength(e) {
    this._isDestroyed || this.ensureDevice(() => this.setPointClusterStrength(e)) || (this.graph.inputClusterStrength = e, this.simulation.isPointClusterUpdateNeeded = !0);
  }
  /**
   * Sets which points are pinned (fixed) in position.
   *
   * Pinned points:
   * - Do not move due to physics forces (gravity, repulsion, link forces, etc.)
   * - Still participate in force calculations (other nodes are attracted to/repelled by them)
   * - Can still be dragged by the user if `enableDrag` is true
   *
   * @param {number[] | null} pinnedIndices - Array of point indices to pin. Set to `[]` or `null` to unpin all points.
   * @example
   *   // Pin points 0 and 5
   *   graph.setPinnedPoints([0, 5])
   *
   *   // Unpin all points
   *   graph.setPinnedPoints([])
   *   graph.setPinnedPoints(null)
   */
  setPinnedPoints(e) {
    var t;
    this._isDestroyed || this.ensureDevice(() => this.setPinnedPoints(e)) || (this.graph.inputPinnedPoints = e && e.length > 0 ? e : void 0, (t = this.points) == null || t.updatePinnedStatus(), this.requestRender());
  }
  /**
   * Renders the graph and starts rendering.
   * Does NOT modify simulation state - use start(), stop(), pause(), unpause() to control simulation.
   *
   * @param {number} [simulationAlpha] - Optional alpha value to set.
   *   - If 0: Sets alpha to 0, simulation stops after one frame (graph becomes static).
   *   - If positive: Sets alpha to that value.
   *   - If undefined: Keeps current alpha value.
   * @param {number} [transitionDuration] - Duration in milliseconds for any transition started by
   *   this render (from a preceding `setPointPositions` / `setPointColors` / … update), for this call
   *   only. `0` snaps with no animation; `undefined` (default) uses `config.transitionDuration`.
   *   To snap without changing the alpha, pass `render(undefined, 0)`.
   */
  render(e, t) {
    var d, u, f, p;
    if (this._isDestroyed || this.ensureDevice(() => this.render(e, t))) return;
    if (this.isHeadless) {
      this.update(e);
      return;
    }
    this.graph.updatePoints(), this.graph.updateLinks();
    const { fitViewOnInit: i, fitViewDelay: n, fitViewPadding: s, fitViewDuration: o, fitViewByPointsInRect: r, fitViewByPointIndices: a, initialZoomLevel: l } = this.config;
    if (!this.graph.pointsNumber && !this.graph.linksNumber) {
      this.graph.update(), (d = this.points) == null || d.updateRingColor(), this.stopFrames(), this.camera.stopRotationInertia(), X(this.canvas).style("cursor", null), this.device && (this.device.beginRenderPass({
        clearColor: this.store.backgroundColor,
        clearDepth: 1,
        clearStencil: 0
      }).end(), this.device.submit());
      return;
    }
    this._isFirstRenderAfterInit && i && l === void 0 && (this._fitViewOnInitTimeoutID = window.setTimeout(() => {
      a ? this.fitViewByPointIndices(a, o, s) : r && !this.store.is3D ? this.setZoomTransformByPointPositions(
        new Float32Array(this.flatten(r)),
        o,
        void 0,
        s
      ) : this.fitView(o, s);
    }, n)), this.transition.setDurationOverride(t), this.update(e, { animate: !0 }), this.transition.isPendingFor(F.Positions) && this.store.isSimulationRunning && this.transition.duration > 0 && !this._isFirstRenderAfterInit && (this.store.isSimulationRunning = !1, (f = (u = this.config).onSimulationPause) == null || f.call(u));
    const c = (p = this.points) == null ? void 0 : p.currentPositionTexture;
    this.transition.isPending && (!c || c.destroyed) && this.transition.abort(), this.transition.start(), this._shouldForceHoverDetection = !0, this.requestRender(), this._isFirstRenderAfterInit = !1;
  }
  /**
   * Center the view on a point and zoom in, by point index. In 3D mode, centers
   * the orbit camera on the point and divides its current distance by `scale`.
   * @param index The index of the point in the array of points.
   * @param duration Duration of the animation transition in milliseconds (`700` by default).
   * @param scale Scale value to zoom in or out (`3` by default).
   * @param canZoomOut Set to `false` to prevent zooming out from the point (`true` by default).
   * @param enableSimulation Whether to run the simulation during the zoom transition (`true` by default).
   * @note An **absent** point (removed via a `NaN` position — see `setPointPositions`) is not a
   * zoom target: the call is a no-op, same as hover and selection never landing on one.
   */
  zoomToPointByIndex(e, t = 700, i = 3, n = !0, s = !0) {
    if (this._isDestroyed || (this.cancelPendingFitViewOnInit(), this.ensureDevice(() => this.zoomToPointByIndex(e, t, i, n, s))) || !this.device || !this.points || !this.canvasD3Selection || this.graph.isPointAbsent(e)) return;
    if (this.store.is3D) {
      if (!Number.isFinite(i) || i <= 0) return;
      const u = this.getPointPositions({ dimensions: 3 }), f = e * 3, p = [u[f], u[f + 1], u[f + 2]];
      if (!p.every(Number.isFinite)) return;
      const { distance: m } = this.camera.getState(), g = m / i;
      this.camera.setState({
        target: p,
        distance: n ? g : Math.min(m, g)
      }, this.canvasD3Selection, t), this.requestRender();
      return;
    }
    if (this.warnIf3D("zoomToPointByIndex")) return;
    const { store: { screenSize: o } } = this, r = N(this.device, this.points.currentPositionFbo);
    if (e === void 0) return;
    const a = r[e * 4 + 0], l = r[e * 4 + 1];
    if (a === void 0 || l === void 0) return;
    const c = this.zoomInstance.getDistanceToPoint([a, l]), d = n ? i : Math.max(this.getZoomLevel(), i);
    if (c < Math.min(o[0], o[1]))
      this.setZoomTransformByPointPositions(new Float32Array([a, l]), t, d, void 0, s);
    else {
      this.zoomInstance.shouldEnableSimulationDuringZoomOverride = s;
      const u = this.zoomInstance.getTransform([a, l], d), f = this.zoomInstance.getMiddlePointTransform([a, l]);
      this.canvasD3Selection.transition().ease(Dt).duration(t / 2).call(this.zoomInstance.behavior.transform, f).transition().ease(Tt).duration(t / 2).call(this.zoomInstance.behavior.transform, u);
    }
  }
  /**
   * Zoom the view in or out to the specified zoom level.
   * @param value Zoom level
   * @param duration Duration of the zoom in/out transition.
   * @param enableSimulation Whether to run the simulation during the zoom transition (`true` by default).
   */
  zoom(e, t = 0, i = !0) {
    this._isDestroyed || this.setZoomLevel(e, t, i);
  }
  /**
   * Zoom the view in or out to the specified zoom level.
   * @param value Zoom level
   * @param duration Duration of the zoom in/out transition.
   * @param enableSimulation Whether to run the simulation during the zoom transition (`true` by default).
   */
  setZoomLevel(e, t = 0, i = !0) {
    if (this._isDestroyed || (this.cancelPendingFitViewOnInit(), this.ensureDevice(() => this.setZoomLevel(e, t, i))) || this.warnIf3D("setZoomLevel") || !this.canvasD3Selection) return;
    const n = Z(...this.store.screenSize, this.config.viewPadding), s = [n.centerX, n.centerY];
    this.zoomInstance.shouldEnableSimulationDuringZoomOverride = i, t === 0 ? this.canvasD3Selection.call(this.zoomInstance.behavior.scaleTo, e, s) : this.canvasD3Selection.transition().duration(t).call(this.zoomInstance.behavior.scaleTo, e, s);
  }
  /**
   * Get zoom level.
   * @returns Zoom level value of the view.
   */
  getZoomLevel() {
    return this._isDestroyed || this.warnIf3D("getZoomLevel") ? 0 : this.zoomInstance.eventTransform.k;
  }
  /**
   * Get current point coordinates.
   * @param options Use `{ dimensions: 3 }` to return `[x, y, z]` coordinates.
   * @returns `Float32Array` of point positions. A typed array is used so read-back
   * stays within V8 limits above ~2^27 elements (plain `number[]` densification
   * throws / OOMs; that also broke `fitView` which reads through this path).
   * @note An **absent** point (removed via a `NaN` position — see `setPointPositions`) reads back
   * as `NaN`, mirroring the input — not as its last on-screen coordinate. This keeps removal
   * detectable from the read-back and keeps absent points out of `fitView`.
   */
  getPointPositions(e) {
    if (this._isDestroyed || !this.device || !this.points) return new Float32Array(0);
    if (this.graph.pointsNumber === void 0) return new Float32Array(0);
    const t = (e == null ? void 0 : e.dimensions) ?? 2, i = N(this.device, this.points.currentPositionFbo), n = new Float32Array(this.graph.pointsNumber * t);
    for (let s = 0; s < this.graph.pointsNumber; s += 1) {
      if (this.graph.isPointAbsent(s)) {
        n[s * t] = NaN, n[s * t + 1] = NaN, t === 3 && (n[s * t + 2] = NaN);
        continue;
      }
      const o = i[s * 4 + 0], r = i[s * 4 + 1];
      o !== void 0 && r !== void 0 && (n[s * t] = o, n[s * t + 1] = r, t === 3 && (n[s * t + 2] = i[s * 4 + 3] ?? 0));
    }
    return n;
  }
  /**
   * Get current cluster coordinates.
   * @param options Use `{ dimensions: 3 }` to return `[x, y, z]` coordinates, and
   * `{ nonBlocking: true }` to take the latest positions the GPU has handed back without
   * stalling for the current ones.
   * @returns Array of cluster positions. Do not mutate the returned array.
   */
  getClusterPositions(e) {
    return this.simulation.getClusterPositions(e);
  }
  /**
   * Center and zoom in/out the view to fit all points in the scene.
   * In 3D mode the camera frames the bounding sphere of the points instead
   * (`enableSimulation` has no effect there).
   * @param duration Duration of the center and zoom in/out animation in milliseconds (`250` by default).
   * @param padding Padding around the viewport in percentage (`0.1` by default).
   * @param enableSimulation Whether to run the simulation during the zoom transition (`true` by default).
   */
  fitView(e = 250, t = 0.1, i = !0) {
    if (!this._isDestroyed && (this.cancelPendingFitViewOnInit(), !this.ensureDevice(() => this.fitView(e, t, i)))) {
      if (this.store.is3D) {
        this.canvasD3Selection && (this.camera.fitToPositions(this.canvasD3Selection, this.getFitViewPositions3D(), 3, t, e), this.requestRender());
        return;
      }
      this.setZoomTransformByPointPositions(this.getFitViewPositions(), e, void 0, t, i);
    }
  }
  /**
   * Center and zoom in/out the view to fit points by their indices in the scene.
   * @param indices Point indices to fit in the view.
   * @param duration Duration of the center and zoom in/out animation in milliseconds (`250` by default).
   * @param padding Padding around the viewport in percentage (`0.1` by default).
   * @param enableSimulation Whether to run the simulation during the zoom transition (`true` by default).
   */
  fitViewByPointIndices(e, t = 250, i = 0.1, n = !0) {
    if (this._isDestroyed || (this.cancelPendingFitViewOnInit(), this.ensureDevice(() => this.fitViewByPointIndices(e, t, i, n)))) return;
    if (this.store.is3D) {
      const r = this.getFitViewPositions3D(), a = new Float32Array(e.length * 3);
      for (const [l, c] of e.entries())
        a[l * 3] = r[c * 3], a[l * 3 + 1] = r[c * 3 + 1], a[l * 3 + 2] = r[c * 3 + 2];
      this.canvasD3Selection && (this.camera.fitToPositions(this.canvasD3Selection, a, 3, i, t), this.requestRender());
      return;
    }
    const s = this.getFitViewPositions(), o = new Float32Array(e.length * 2);
    for (const [r, a] of e.entries())
      o[r * 2] = s[a * 2], o[r * 2 + 1] = s[a * 2 + 1];
    this.setZoomTransformByPointPositions(o, t, void 0, i, n);
  }
  /**
   * Center and zoom in/out the view to fit points by their positions in the scene.
   * @param positions Flat array of point coordinates as `[x0, y0, x1, y1, ...]`
   * (`[x0, y0, z0, x1, y1, z1, ...]` in 3D mode).
   * @param duration Duration of the center and zoom in/out animation in milliseconds (`250` by default).
   * @param padding Padding around the viewport in percentage (`0.1` by default).
   * @param enableSimulation Whether to run the simulation during the zoom transition (`true` by default).
   */
  fitViewByPointPositions(e, t = 250, i = 0.1, n = !0) {
    if (!this._isDestroyed && (this.cancelPendingFitViewOnInit(), !this.ensureDevice(() => this.fitViewByPointPositions(e, t, i, n)))) {
      if (this.store.is3D) {
        this.canvasD3Selection && (this.camera.fitToPositions(this.canvasD3Selection, e, 3, i, t), this.requestRender());
        return;
      }
      this.setZoomTransformByPointPositions(new Float32Array(e), t, void 0, i, n);
    }
  }
  /**
   * Sets the zoom transform so that the given point positions fit in the viewport, with optional animation.
   *
   * @param positions Flat array of point coordinates as `[x0, y0, x1, y1, ...]`.
   * @param duration Animation duration in milliseconds. Default `250`.
   * @param scale Optional scale factor; if omitted, scale is chosen to fit the positions.
   * @param padding Padding around the viewport as a fraction (e.g. `0.1` = 10%). Default `0.1`.
   * @param enableSimulation Whether to run the simulation during the zoom transition (`true` by default).
   */
  setZoomTransformByPointPositions(e, t = 250, i, n = 0.1, s = !0) {
    var r, a;
    if (this._isDestroyed || (this.cancelPendingFitViewOnInit(), this.ensureDevice(() => this.setZoomTransformByPointPositions(e, t, i, n, s))) || this.warnIf3D("setZoomTransformByPointPositions", "use `fitViewByPointPositions` instead")) return;
    this.zoomInstance.shouldEnableSimulationDuringZoomOverride = s, this.resizeCanvas();
    const o = this.zoomInstance.getTransform(e, i, n);
    t <= 0 ? (r = this.canvasD3Selection) == null || r.call(this.zoomInstance.behavior.transform, o) : (a = this.canvasD3Selection) == null || a.transition().ease(Re).duration(t).call(this.zoomInstance.behavior.transform, o);
  }
  /**
   * Find point indices inside a rectangular area.
   *
   * **Important:** This method is synchronous and must only be called when the graph is ready.
   * Ensure `await graph.ready` has resolved (or use the result inside `graph.ready.then(...)`) before
   * calling. If called before initialization completes, returns an empty array.
   *
   * @param rect - Array of two corner points `[[left, top], [right, bottom]]`.
   * The coordinates should be from 0 to the width/height of the canvas.
   * @returns Array of point indices inside the rectangle.
   */
  findPointsInRect(e) {
    if (this._isDestroyed) return [];
    if (!this.isReady || !this.device || !this.points) return [];
    if (this.store.is3D) {
      const [[i, n], [s, o]] = e, r = Math.min(i, s), a = Math.max(i, s), l = Math.min(n, o), c = Math.max(n, o);
      return this._findPointsInScreenArea(([d, u]) => d >= r && d <= a && u >= l && u <= c);
    }
    const t = this.store.screenSize[1];
    return this.store.searchArea = [[e[0][0], t - e[1][1]], [e[1][0], t - e[0][1]]], this.points.findPointsInRect() ? et(N(this.device, this.points.searchFbo), this.graph.pointsNumber) : [];
  }
  /**
   * Find point indices inside a polygon area.
   *
   * **Important:** This method is synchronous and must only be called when the graph is ready.
   * Ensure `await graph.ready` has resolved (or use the result inside `graph.ready.then(...)`) before
   * calling. If called before initialization completes, returns an empty array.
   *
   * @param polygonPath - Array of points `[[x1, y1], [x2, y2], ..., [xn, yn]]` that defines the polygon.
   * The coordinates should be from 0 to the width/height of the canvas.
   * @returns Array of point indices inside the polygon.
   */
  findPointsInPolygon(e) {
    if (this._isDestroyed) return [];
    if (!this.isReady || !this.device || !this.points) return [];
    if (e.length < 3)
      return console.warn("Polygon path requires at least 3 points to form a polygon."), [];
    if (this.store.is3D) return this._findPointsInScreenArea((n) => is(n, e));
    const t = this.store.screenSize[1], i = e.map(([n, s]) => [n, t - s]);
    return this.points.updatePolygonPath(i), this.points.findPointsInPolygon() ? et(N(this.device, this.points.searchFbo), this.graph.pointsNumber) : [];
  }
  /**
   * Get point indices that are neighbors of the given point(s) — connected by a link in either direction.
   * @param pointIndices A single point index or an array of point indices.
   * @returns Deduplicated array of neighboring point indices.
   */
  getNeighboringPointIndices(e) {
    return this._isDestroyed ? [] : this.graph.getNeighboringPointIndices(e);
  }
  /**
   * Get link indices where both endpoints are within the given point(s).
   * @param pointIndices A single point index or an array of point indices.
   * @returns Deduplicated array of link indices connecting points within the provided set.
   */
  getConnectedLinkIndices(e) {
    return this._isDestroyed ? [] : this.graph.getConnectedLinkIndices(e);
  }
  /**
   * Get point indices at the endpoints of the given link(s).
   * @param linkIndices A single link index or an array of link indices.
   * @returns Deduplicated array of point indices at the ends of the provided links.
   */
  getConnectedPointIndices(e) {
    return this._isDestroyed ? [] : this.graph.getConnectedPointIndices(e);
  }
  spaceToScreenPosition(e, t) {
    return this._isDestroyed ? [0, 0] : ((t == null ? void 0 : t.dimensions) ?? 2) === 3 ? this.store.is3D ? this.camera.project(e) : (console.warn("cosmos.gl: `spaceToScreenPosition` with `{ dimensions: 3 }` is only available in 3D mode"), [0, 0]) : this.store.is3D ? (console.warn("cosmos.gl: `spaceToScreenPosition` in 3D mode requires `{ dimensions: 3 }`"), [0, 0]) : this.zoomInstance.convertSpaceToScreenPosition(e);
  }
  /**
   * Get the 3D orbit camera's current state (3D mode only).
   * @returns The camera state (`target`, `distance`, `azimuth`, `polar`),
   * or `undefined` in 2D mode.
   */
  getCameraState() {
    if (!(this._isDestroyed || !this.store.is3D))
      return this.camera.getState();
  }
  /**
   * Set the 3D orbit camera's state for programmatic camera control (3D mode only).
   * Cancels an in-progress `fitView` animation.
   *
   * When the new `distance` is far beyond the last fitted scene radius (for example
   * jumping into rescaled `[0, spaceSize]` space after init framed raw input bounds),
   * the camera grows its scene radius so automatic near/far planes and dolly limits
   * match the new framing — otherwise the cloud can depth-clip to thin slivers.
   *
   * @param state Any subset of `target`, `distance`, `azimuth` and `polar`.
   * @param duration Animation duration in milliseconds; `0` (default) applies instantly.
   */
  setCameraState(e, t = 0) {
    if (!this._isDestroyed) {
      if (this.cancelPendingFitViewOnInit(), !this.store.is3D) {
        console.warn("cosmos.gl: `setCameraState` is only available in 3D mode");
        return;
      }
      this.camera.setState(e, this.canvasD3Selection, t), this.requestRender();
    }
  }
  screenToSpacePosition(e, t) {
    if (this._isDestroyed) return ((t == null ? void 0 : t.dimensions) ?? 2) === 3 ? [0, 0, 0] : [0, 0];
    if (((t == null ? void 0 : t.dimensions) ?? 2) === 3) {
      if (!this.store.is3D)
        return console.warn("cosmos.gl: `screenToSpacePosition` with `{ dimensions: 3 }` is only available in 3D mode"), [0, 0, 0];
      const i = this.camera.target;
      return this.camera.unprojectOnPlane(e, [i[0], i[1], i[2]]);
    }
    return this.store.is3D ? (console.warn("cosmos.gl: `screenToSpacePosition` in 3D mode requires `{ dimensions: 3 }`"), [0, 0]) : this.zoomInstance.convertScreenToSpacePosition(e);
  }
  /**
   * Converts the point radius value from the space coordinate system to the screen coordinate system.
   * @param spaceRadius Radius of point in the space coordinate system.
   * @returns Radius of point in the screen coordinate system.
   */
  spaceToScreenRadius(e) {
    return this._isDestroyed || this.warnIf3D("spaceToScreenRadius") ? 0 : this.zoomInstance.convertSpaceToScreenRadius(e);
  }
  /**
   * Get point radius by its index, as drawn: while point sizes transition, it moves with them.
   * @param index Index of the point.
   * @returns Radius of the point.
   */
  getPointRadiusByIndex(e) {
    var n;
    if (this._isDestroyed || this.graph.pointSizes === void 0 && this.graph.pointImageSizes === void 0 || !this.graph.isPointIndex(e)) return;
    const t = this.points && this.transition.isActiveFor(F.PointSizes) ? this.points.getAnimatedSize(e, this.transition.progress) : this.graph.getResolvedPointSize(e), i = (n = this.graph.pointImageSizes) == null ? void 0 : n[e];
    return Math.max(t, i ?? 0);
  }
  /**
   * Gets a point's rendered size in CSS pixels in 3D mode.
   * In 2D, callers should use the zoom transform directly.
   */
  getPointScreenRadiusByIndex(e, t) {
    if (!this.store.is3D) return;
    const i = this.getPointRadiusByIndex(e);
    if (i === void 0) return;
    if (!t) {
      const r = this.getPointPositions({ dimensions: 3 });
      if (!r.length) return;
      const a = e * 3, l = r[a], c = r[a + 1], d = r[a + 2];
      if (l === void 0 || c === void 0 || d === void 0) return;
      t = [l, c, d];
    }
    const n = this.camera.getPixelsPerSpaceUnit(t);
    if (n === void 0) return;
    const s = i * this.config.pointSizeScale, o = this.config.scalePointsOnZoom ? s * n : s * Math.min(5, Math.max(1, n * 0.01));
    return o <= 0 ? 0 : Math.min(Math.max(o, 1 / this.config.pixelRatio), this.store.maxPointSize);
  }
  /**
   * Gets how many CSS pixels a space unit spans at `position` in 3D mode — the perspective
   * analog of the 2D zoom factor, so the `scalePointsOnZoom` / `scaleLinksOnZoom` sizing rules
   * carry over to 3D unchanged.
   * @returns `undefined` in 2D mode, or when the position is behind the camera.
   */
  getPixelsPerSpaceUnit(e) {
    if (!(this._isDestroyed || !this.store.is3D))
      return this.camera.getPixelsPerSpaceUnit(e);
  }
  /**
   * Track multiple point positions by their indices on each Cosmos tick.
   *
   * The tracked set is declarative: an index follows its point whenever that
   * point exists. Growing or shrinking the point count later keeps tracking
   * correct — an index past the current count simply reports nothing until the
   * count grows to include it. Tracking may also be set up before the first
   * `setPointPositions` call.
   * @param indices Array of points indices.
   */
  trackPointPositionsByIndices(e) {
    this._isDestroyed || this.ensureDevice(() => this.trackPointPositionsByIndices(e)) || this.points && this.points.trackPointsByIndices(e);
  }
  getTrackedPointPositionsMap(e) {
    return this._isDestroyed || !this.points ? /* @__PURE__ */ new Map() : ((e == null ? void 0 : e.dimensions) ?? 2) === 3 ? this.points.getTrackedPositionsMap(3, e == null ? void 0 : e.nonBlocking) : this.points.getTrackedPositionsMap(2, e == null ? void 0 : e.nonBlocking);
  }
  /**
   * Get current coordinates of the tracked points as an array.
   * @param options Use `{ dimensions: 3 }` to return `[x, y, z]` coordinates.
   * @returns Array of point positions for tracked points only.
   * The positions are ordered by the tracking indices (same order as provided to trackPointPositionsByIndices).
   * Returns an empty array if no points are being tracked.
   */
  getTrackedPointPositionsArray(e) {
    return this._isDestroyed || !this.points ? [] : this.points.getTrackedPositionsArray((e == null ? void 0 : e.dimensions) ?? 2);
  }
  getSampledPointPositionsMap(e) {
    return this._isDestroyed || !this.points ? /* @__PURE__ */ new Map() : ((e == null ? void 0 : e.dimensions) ?? 2) === 3 ? this.points.getSampledPointPositionsMap(3) : this.points.getSampledPointPositionsMap(2);
  }
  /**
   * For the points that are currently visible on the screen, get a sample of point indices and positions.
   * The resulting number of points will depend on the `pointSamplingDistance` configuration property,
   * and the sampled points will be evenly distributed.
   * @param options Use `{ dimensions: 3 }` to return `[x, y, z]` coordinates.
   * @returns An object containing arrays of point indices and positions.
   */
  getSampledPoints(e) {
    return this._isDestroyed || !this.points ? { indices: [], positions: [] } : this.points.getSampledPoints((e == null ? void 0 : e.dimensions) ?? 2);
  }
  getSampledLinkPositionsMap(e) {
    return this._isDestroyed || !this.lines ? /* @__PURE__ */ new Map() : ((e == null ? void 0 : e.dimensions) ?? 2) === 3 ? this.lines.getSampledLinkPositionsMap(3) : this.lines.getSampledLinkPositionsMap(2);
  }
  /**
   * For the links that are currently visible on the screen, get a sample of link indices, midpoint positions, and angles.
   * The resulting number of links will depend on the `linkSamplingDistance` configuration property,
   * and the sampled links will be evenly distributed.
   * Positions are in data space; angles are in radians for screen-space rotation (0 = right, positive = clockwise, e.g. for CSS rotation).
   */
  getSampledLinks(e) {
    return this._isDestroyed || !this.lines ? { indices: [], positions: [], angles: [] } : this.lines.getSampledLinks((e == null ? void 0 : e.dimensions) ?? 2);
  }
  /**
   * Gets the X-axis of rescaling function.
   *
   * This scale is automatically created when position rescaling is enabled.
   */
  getScaleX() {
    if (!(this._isDestroyed || !this.points))
      return this.points.scaleX;
  }
  /**
   * Gets the Y-axis of rescaling function.
   *
   * This scale is automatically created when position rescaling is enabled.
   */
  getScaleY() {
    if (!(this._isDestroyed || !this.points))
      return this.points.scaleY;
  }
  /**
   * Start the simulation.
   * This only controls the simulation state, not rendering.
   * If the simulation is already running, calling `start(alpha)` reheats it by
   * resetting `alpha` and `simulationProgress` without firing
   * `onSimulationStart` again.
   * @param alpha Value from 0 to 1. The higher the value, the more initial energy the simulation will get.
   */
  start(e = 1) {
    var i, n;
    if (this._isDestroyed || this.ensureDevice(() => this.start(e)) || !this.config.enableSimulation || !this.graph.pointsNumber) return;
    this.transition.isActiveFor(F.Positions) && this.transition.end(!0);
    const t = this.store.isSimulationRunning;
    this.store.isSimulationRunning = !0, this.store.simulationProgress = 0, this.store.alpha = e, t || (n = (i = this.config).onSimulationStart) == null || n.call(i), this.requestRender();
  }
  /**
   * Stop the simulation. This stops the simulation and resets its state.
   * Use start() to begin a new simulation cycle.
   */
  stop() {
    var t, i;
    if (this._isDestroyed) return;
    const e = this.store.isSimulationRunning || this.store.alpha > 0 || this.store.simulationProgress > 0;
    this.store.isSimulationRunning = !1, this.store.simulationProgress = 0, this.store.alpha = 0, e && ((i = (t = this.config).onSimulationEnd) == null || i.call(t));
  }
  /**
   * Pause the simulation. When paused, the simulation stops running
   * but preserves its current state (progress, alpha).
   * Can be resumed using the unpause method.
   */
  pause() {
    var e, t;
    this._isDestroyed || this.ensureDevice(() => this.pause()) || this.store.isSimulationRunning && (this.store.isSimulationRunning = !1, (t = (e = this.config).onSimulationPause) == null || t.call(e));
  }
  /**
   * Unpause the simulation. This method resumes a paused
   * simulation and continues its execution.
   */
  unpause() {
    var e, t;
    this._isDestroyed || this.ensureDevice(() => this.unpause()) || this.config.enableSimulation && (this.store.isSimulationRunning || (this.transition.isActiveFor(F.Positions) && this.transition.end(!0), this.store.isSimulationRunning = !0, (t = (e = this.config).onSimulationUnpause) == null || t.call(e), this.requestRender()));
  }
  /** Draws one frame under an external scheduler. A running simulation advances once. */
  renderOneFrame() {
    this._isDestroyed || this.isHeadless || !this.isReady || (this.store.alpha < he && this.store.isSimulationRunning && this.end(), this.renderFrame());
  }
  /** Draws into a host-owned pass without clearing, ending, or submitting it. */
  drawToRenderPass(e, t) {
    var n, s, o, r, a, l;
    if (this._isDestroyed || !this.isReady) return;
    const i = (t == null ? void 0 : t.links) !== !1 && this.config.renderLinks !== !1 && !!this.graph.linksNumber;
    if (t != null && t.picking) {
      this.store.is3D && t.points !== !1 && ((n = this.points) == null || n.drawPicking(e, t.picking.alpha)), i && ((s = this.lines) == null || s.drawPicking(e, t.picking.alpha, t.picking.linkIndexOffset)), !this.store.is3D && t.points !== !1 && ((o = this.points) == null || o.drawPicking(e, t.picking.alpha));
      return;
    }
    this.store.is3D && (t == null ? void 0 : t.points) !== !1 && ((r = this.points) == null || r.draw(e)), i && ((a = this.lines) == null || a.draw(e)), !this.store.is3D && (t == null ? void 0 : t.points) !== !1 && ((l = this.points) == null || l.draw(e));
  }
  /** Sets a host-picked point hover without firing pointer callbacks. */
  setHostHoveredPoint(e) {
    this._isDestroyed || (this.store.hostHoveredPointIndex = e, this.requestRender());
  }
  /** Sets a host-picked link hover without firing pointer callbacks. */
  setHostHoveredLink(e) {
    this._isDestroyed || (this.store.hostHoveredLinkIndex = e, this.requestRender());
  }
  /** Sets an externally controlled 2D view without dispatching a zoom gesture. */
  setViewTransform(e, t) {
    var i, n, s;
    this._isDestroyed || this.ensureDevice(() => this.setViewTransform(e, t)) || (t && (this.store.updateScreenSize(...t), (i = this.points) == null || i.updateSampledPointsGrid(), (n = this.lines) == null || n.updateSampledLinksGrid(), (s = this.lines) == null || s.updateLinkIndexFbo()), this.zoomInstance.applyEventTransform(new Qe(e.k, e.x, e.y)), this.markPickingBuffersStale(), this.requestRender());
  }
  /** Returns the current GPU position texture and its version. Do not retain its ping-pong texture across steps. */
  getPointPositionTexture() {
    return this.simulation.getPointPositionTexture();
  }
  /** Reads positions synchronously into an optional reusable destination. */
  getPointPositionsArray(e, t) {
    return this.simulation.getPointPositionsArray(e, t);
  }
  /** Reads a position snapshot after a GPU fence, without synchronously waiting for the simulation. */
  async getPointPositionsAsync(e, t) {
    return await this.simulation.getPointPositionsAsync(e, t);
  }
  /** Moves a point in live simulation space, preserving other points and pending transitions. */
  setPointPosition(e, t, i, n) {
    var s, o;
    this._isDestroyed || this.ensureDevice(() => this.setPointPosition(e, t, i, n)) || ((s = this.points) == null || s.discardPendingPick(), (o = this.lines) == null || o.discardPendingPick(), this.simulation.setPointPosition(e, t, i, n), this.markPickingBuffersStale(), this._shouldForceHoverDetection = !0, this.requestRender());
  }
  /** Moves selected points in live simulation space. Coordinates use the requested stride. */
  setPointPositionsByIndices(e, t, i) {
    var n, s;
    this._isDestroyed || this.ensureDevice(() => this.setPointPositionsByIndices(e, t, i)) || ((n = this.points) == null || n.discardPendingPick(), (s = this.lines) == null || s.discardPendingPick(), this.simulation.setPointPositionsByIndices(e, t, i), this.markPickingBuffersStale(), this._shouldForceHoverDetection = !0, this.requestRender());
  }
  /** Pins or unpins one point without rebuilding the whole pin texture. */
  setPinnedPoint(e, t) {
    this.simulation.setPinnedPoint(e, t);
  }
  /** Whether the point is pinned. */
  isPointPinned(e) {
    return this.simulation.isPointPinned(e);
  }
  /** Runs one simulation step, including while paused. */
  step() {
    this._isDestroyed || this.ensureDevice(() => this.step()) || this.config.enableSimulation && this.store.pointsTextureSize && (this.runSimulationStep(!0), (this.isHeadless || !this.config.enableRenderLoop) && this.store.alpha < he && this.store.isSimulationRunning && this.end(), this.requestRender());
  }
  /**
   * The init fit is scheduled `fitViewDelay` after the first render; a camera set
   * explicitly in the meantime (a gesture, a restored view) must not be fitted away.
   */
  cancelPendingFitViewOnInit() {
    window.clearTimeout(this._fitViewOnInitTimeoutID), this._fitViewOnInitTimeoutID = void 0;
  }
  /**
   * Destroy this Cosmos instance.
   */
  destroy() {
    var e, t, i, n, s;
    this._isDestroyed || (this._isDestroyed = !0, this.isReady = !1, this.transition.abort(), window.clearTimeout(this._fitViewOnInitTimeoutID), this.cancelLongPress(), this.stopFrames(), this.camera.stopRotationInertia(), this.canvasD3Selection && this.canvasD3Selection.on(".cosmos", null).on(".drag", null).on(".zoom", null), X(document).on(`.cosmos-${this._instanceId}`, null), (e = this.zoomInstance) != null && e.behavior && this.zoomInstance.behavior.on("start.detect", null).on("zoom.detect", null).on("end.detect", null), (t = this.dragInstance) != null && t.behavior && this.dragInstance.behavior.on("start.detect", null).on("drag.detect", null).on("end.detect", null), (i = this.fpsMonitor) == null || i.destroy(), (n = this.lines) == null || n.destroy(), this.simulation.destroy(), this.shouldDestroyDevice && this.canvas && this.canvas.parentNode && this.canvas.parentNode.removeChild(this.canvas), this.attributionDivElement && this.attributionDivElement.parentNode && this.attributionDivElement.parentNode.removeChild(this.attributionDivElement), (s = document.getElementById("gl-bench-style")) == null || s.remove(), this.canvasD3Selection = void 0, this.camera.canvasSelection = void 0, this.attributionDivElement = void 0);
  }
  /**
   * Applies pending data changes (positions, colors, sizes, shapes, links, forces, clusters)
   * to the graph visualization. Call this after setting data via methods like `setPointPositions`,
   * `setPointColors`, `setLinks`, etc. if you need to apply changes without calling `render()`.
   */
  create() {
    if (this._isDestroyed || this.ensureDevice(() => this.create()) || !this.points || !this.lines) return;
    const { positionsUpdated: e } = this.simulation.applyDataUpdates();
    e && (this.maybeInitializeCamera(), this.lines.isLinkIndexBufferStale = !0), this.isPointColorUpdateNeeded && this.points.updateColor(), (this.isPointRingColorUpdateNeeded || e) && this.points.updateRingColor(), this.isPointStrokeColorUpdateNeeded && this.points.updateStrokeColor(), this.isPointStrokeWidthUpdateNeeded && this.points.updateStrokeWidth(), this.isPointShapeUpdateNeeded && this.points.updateShape(), this.isPointImageIndicesUpdateNeeded && this.points.updateImageIndices(), this.isPointImageSizesUpdateNeeded && this.points.updateImageSizes(), this.points.updateRenderOrder(), this.isLinksUpdateNeeded && this.lines.updatePointsBuffer(), this.isLinkColorUpdateNeeded && this.lines.updateColor(), this.isLinkWidthUpdateNeeded && this.lines.updateWidth(), this.isLinkArrowUpdateNeeded && this.lines.updateArrow(), this.isLinkStyleUpdateNeeded && this.lines.updateStyle(), this.isPointColorUpdateNeeded = !1, this.isPointRingColorUpdateNeeded = !1, this.isPointStrokeColorUpdateNeeded = !1, this.isPointStrokeWidthUpdateNeeded = !1, this.isPointShapeUpdateNeeded = !1, this.isPointImageIndicesUpdateNeeded = !1, this.isPointImageSizesUpdateNeeded = !1, this.isLinksUpdateNeeded = !1, this.isLinkColorUpdateNeeded = !1, this.isLinkWidthUpdateNeeded = !1, this.isLinkArrowUpdateNeeded = !1, this.isLinkStyleUpdateNeeded = !1;
  }
  /**
   * Converts an array of tuple positions to a single array containing all coordinates sequentially
   * @param pointPositions An array of tuple positions
   * @returns A flatten array of coordinates
   */
  flatten(e) {
    return e.flat();
  }
  /**
   * Converts a flat array of point positions to a tuple pairs representing coordinates
   * @param pointPositions A flattened array of coordinates
   * @returns An array of tuple positions
   */
  pair(e) {
    const t = Math.floor(e.length / 2), i = new Array(t);
    for (let n = 0; n < t; n++)
      i[n] = [e[n * 2], e[n * 2 + 1]];
    return i;
  }
  /**
   * Restores init-only fields
   * to their pre-update values, preventing runtime changes via setConfig/setConfigPartial.
   */
  preserveInitOnlyFields(e) {
    this.config.initialZoomLevel = e.initialZoomLevel, this.config.randomSeed = e.randomSeed, this.config.attribution = e.attribution;
  }
  getFitViewPositions() {
    return this.transition.isActive && this.transition.isActiveFor(F.Positions) && !!this.graph.pointPositions && this.graph.pointPositions ? new Float32Array(this.graph.pointPositions) : this.getPointPositions();
  }
  /**
   * 3D counterpart of `getFitViewPositions`: returns `[x, y, z, ...]` triplets —
   * the transition target positions during an active position transition,
   * otherwise the current GPU positions.
   */
  getFitViewPositions3D() {
    return this.transition.isActive && this.transition.isActiveFor(F.Positions) && !!this.graph.pointPositions && this.graph.pointPositions && this.graph.pointDimensions === 3 ? this.graph.pointPositions : this.getPointPositions({ dimensions: 3 });
  }
  /**
   * Compares the previous config snapshot with the current `this.config` and
   * applies any necessary side effects (updating renderers, store, behaviors, etc.).
   */
  updateStateFromConfig(e) {
    var i, n, s, o, r, a, l, c, d, u, f, p, m, g, v, x, k, b, I, A, w, R, _, O, V, K, $, ne, se, H, ue, fe;
    this.applyEnableSimulationConfigChange(e), e.enableRenderLoop !== this.config.enableRenderLoop && !this.config.enableRenderLoop && this.stopFrames(), e.pointDefaultColor !== this.config.pointDefaultColor && (this.graph.updatePointColor(), (i = this.points) == null || i.updateColor()), e.pointDefaultSize !== this.config.pointDefaultSize && (this.graph.updatePointSize(), (n = this.points) == null || n.updateSize()), e.pointDefaultShape !== this.config.pointDefaultShape && (this.graph.updatePointShape(), (s = this.points) == null || s.updateShape()), e.linkDefaultColor !== this.config.linkDefaultColor && (this.graph.updateLinkColor(), (o = this.lines) == null || o.updateColor()), e.linkDefaultWidth !== this.config.linkDefaultWidth && (this.graph.updateLinkWidth(), (r = this.lines) == null || r.updateWidth()), e.linkDefaultArrows !== this.config.linkDefaultArrows && (this.graph.updateArrows(), (a = this.lines) == null || a.updateArrow()), e.linkDefaultStyle !== this.config.linkDefaultStyle && (this.graph.updateLinkStyles(), (l = this.lines) == null || l.updateStyle()), e.linkColorInterpolateFromEndpoints !== this.config.linkColorInterpolateFromEndpoints && ((c = this.points) == null || c.updateColor()), e.linkBlending !== this.config.linkBlending && ((d = this.lines) == null || d.updateLinkBlending()), (e.curvedLinkSegments !== this.config.curvedLinkSegments || e.curvedLinks !== this.config.curvedLinks) && ((u = this.lines) == null || u.updateCurveLineGeometry()), e.backgroundColor !== this.config.backgroundColor && (this.store.backgroundColor = q(this.config.backgroundColor)), e.hoveredPointRingColor !== this.config.hoveredPointRingColor && this.store.setHoveredPointRingColor(this.config.hoveredPointRingColor), e.focusedPointRingColor !== this.config.focusedPointRingColor && this.store.setFocusedPointRingColor(this.config.focusedPointRingColor), e.pointGreyoutColor !== this.config.pointGreyoutColor && this.store.setGreyoutPointColor(this.config.pointGreyoutColor), e.hoveredLinkColor !== this.config.hoveredLinkColor && this.store.setHoveredLinkColor(this.config.hoveredLinkColor), e.focusedPointIndex !== this.config.focusedPointIndex && this.store.setFocusedPoint(this.config.focusedPointIndex), e.outlinedPointRingColor !== this.config.outlinedPointRingColor && this.store.setOutlinedPointRingColor(this.config.outlinedPointRingColor), e.pointDefaultStrokeColor !== this.config.pointDefaultStrokeColor && this.store.setPointDefaultStrokeColor(this.config.pointDefaultStrokeColor), (e.highlightedPointIndices !== this.config.highlightedPointIndices || e.outlinedPointIndices !== this.config.outlinedPointIndices) && ((f = this.points) == null || f.updatePointStatus()), e.highlightedLinkIndices !== this.config.highlightedLinkIndices && ((p = this.lines) == null || p.updateLinkStatus()), (e.simulationCollisionRadius !== this.config.simulationCollisionRadius || e.simulationCollisionPadding !== this.config.simulationCollisionPadding || (this.config.simulationCollisionRadius === void 0 || this.config.simulationCollisionRadius === 0) && e.pointDefaultSize !== this.config.pointDefaultSize) && (this.simulation.isForceCollisionReady = !1), !this.isHeadless && e.pixelRatio !== this.config.pixelRatio && (m = this.device) != null && m.canvasContext && (this.device.canvasContext.setProps({ useDevicePixels: this.config.pixelRatio }), this.store.maxPointSize = Oe(this.device, this.config.pixelRatio)), e.spaceSize !== this.config.spaceSize && (this.store.adjustSpaceSize(this.config.spaceSize), this.simulation.isForceManyBodyUpdateNeeded = !0, this.resizeCanvas(!0), this.update(this.store.isSimulationRunning ? this.store.alpha : 0)), !this.isHeadless && e.showFPSMonitor !== this.config.showFPSMonitor && (this.config.showFPSMonitor ? this.fpsMonitor = new it(this.canvas, this.store.div) : ((g = this.fpsMonitor) == null || g.destroy(), this.fpsMonitor = void 0)), (e.enableZoom !== this.config.enableZoom || e.enableDrag !== this.config.enableDrag) && this.updateZoomDragBehaviors(), e.pointSamplingDistance !== this.config.pointSamplingDistance && ((v = this.points) == null || v.updateSampledPointsGrid()), e.linkSamplingDistance !== this.config.linkSamplingDistance && ((x = this.lines) == null || x.updateSampledLinksGrid()), e.spaceDimensions !== this.config.spaceDimensions && this.setSpaceDimensions(this.config.spaceDimensions), this.config.cameraRotationInertia || this.camera.stopRotationInertia();
    const t = ((k = e.viewPadding) == null ? void 0 : k.top) !== ((b = this.config.viewPadding) == null ? void 0 : b.top) || ((I = e.viewPadding) == null ? void 0 : I.right) !== ((A = this.config.viewPadding) == null ? void 0 : A.right) || ((w = e.viewPadding) == null ? void 0 : w.bottom) !== ((R = this.config.viewPadding) == null ? void 0 : R.bottom) || ((_ = e.viewPadding) == null ? void 0 : _.left) !== ((O = this.config.viewPadding) == null ? void 0 : O.left);
    if (t && !this.store.is3D && e.spaceDimensions === this.config.spaceDimensions) {
      const [pe, me] = this.store.screenSize, ge = Z(pe, me, e.viewPadding), ve = Z(pe, me, this.config.viewPadding), le = this.zoomInstance.eventTransform;
      (V = this.canvasD3Selection) == null || V.call(this.zoomInstance.behavior.transform, new Qe(
        le.k,
        le.x + ve.centerX - ge.centerX,
        le.y + ve.centerY - ge.centerY
      ));
    }
    (t || e.cameraFov !== this.config.cameraFov || e.cameraNear !== this.config.cameraNear || e.cameraFar !== this.config.cameraFar) && this.store.is3D && this.camera.setViewport(...this.store.screenSize), (e.onLinkClick !== this.config.onLinkClick || e.onLinkContextMenu !== this.config.onLinkContextMenu || e.onLinkMouseOver !== this.config.onLinkMouseOver || e.onLinkMouseOut !== this.config.onLinkMouseOut) && this.store.updateLinkHoveringEnabled(this.config), e.renderLinks !== this.config.renderLinks && (this.config.renderLinks ? ((K = this.lines) == null || K.updatePointsBuffer(), ($ = this.lines) == null || $.updateColor(), (ne = this.lines) == null || ne.updateWidth(), (se = this.lines) == null || se.updateArrow(), (H = this.lines) == null || H.updateStyle(), (ue = this.lines) == null || ue.initPrograms()) : ((fe = this.lines) == null || fe.destroy(), this.processHoverResult(void 0, null))), this.markPickingBuffersStale(), this.requestRender();
  }
  /**
   * Applies `enableSimulation` lifecycle changes triggered by config updates.
   */
  applyEnableSimulationConfigChange(e) {
    var i, n, s, o, r;
    if (e.enableSimulation === this.config.enableSimulation) return;
    if (this.config.enableSimulation) {
      this.transition.end(!0), this.simulation.ensureSimulationModules(), (i = this.points) == null || i.ensureSimulationResources(), this.simulation.isForceManyBodyUpdateNeeded = !0, this.simulation.isForceLinkUpdateNeeded = !0, this.simulation.isForceCenterUpdateNeeded = !0, this.update(1), this.store.simulationProgress = 0, this.store.alpha = 1, this.store.isSimulationRunning = !0, this._shouldForceHoverDetection = !0, (s = (n = this.config).onSimulationStart) == null || s.call(n);
      return;
    }
    const t = this.store.isSimulationRunning || this.store.alpha > 0 || this.store.simulationProgress > 0;
    this.store.isSimulationRunning = !1, this.store.alpha = 0, this.store.simulationProgress = 0, this._shouldForceHoverDetection = !0, t && ((r = (o = this.config).onSimulationEnd) == null || r.call(o)), this.simulation.destroySimulationModules();
  }
  /** Marks every texture that depends on point positions (or their count) for rebuild. */
  markPointPositionsDirty() {
    var t;
    this.simulation.isPointPositionsUpdateNeeded = !0;
    const e = (t = this.points) == null ? void 0 : t.currentPositionTexture;
    e && !e.destroyed && (this.transition.queue(F.Positions), this.graph.hasPointAbsenceChanged() && (this.transition.queue(F.PointSizes), this.transition.queue(F.PointColors))), this.isLinksUpdateNeeded = !0, this.isPointColorUpdateNeeded = !0, this.simulation.isPointSizeUpdateNeeded = !0, this.isPointShapeUpdateNeeded = !0, this.isPointImageIndicesUpdateNeeded = !0, this.isPointImageSizesUpdateNeeded = !0, this.simulation.isPointClusterUpdateNeeded = !0, this.simulation.isForceManyBodyUpdateNeeded = !0, this.simulation.isForceLinkUpdateNeeded = !0, this.simulation.isForceCenterUpdateNeeded = !0;
  }
  /**
   * Switches between 2D and 3D rendering modes: swaps the gesture behaviors
   * (d3-zoom pan/zoom + point drag in 2D, orbit camera in 3D) and rebuilds
   * the mode-specific GPU resources lazily.
   */
  setSpaceDimensions(e) {
    if (this.store.spaceDimensions !== e) {
      if (this.camera.stopRotationInertia(), this.simulation.setSpaceDimensions(e), this.simulation.isForceCollisionReady = !1, this.simulation.markForcesDirty(), this.initPrograms(), e === 3) {
        const [t, i] = this.store.screenSize;
        t && i && this.camera.setViewport(t, i), this.handOffFramingTo3D() || this.maybeInitializeCamera();
      } else
        this.handOffFramingTo2D();
      this.updateZoomDragBehaviors();
    }
  }
  /**
   * Seeds the orbit camera to reproduce the current 2D framing: top-down pose
   * (matching the 2D orientation) over the same screen-center point, at the
   * distance whose perspective scale at the target plane equals the 2D zoom
   * scale `k` — the projection switch then keeps every point (near the target
   * plane) at the same screen position.
   * @returns `false` when there is no viewport to match yet.
   */
  handOffFramingTo3D() {
    const [e, t] = this.store.screenSize;
    if (!e || !t) return !1;
    const i = this.zoomInstance.eventTransform.k, n = Z(e, t, this.config.viewPadding), s = this.zoomInstance.convertScreenToSpacePosition([n.centerX, n.centerY]), o = this.getPointPositions({ dimensions: 3 }), r = o.length ? this.camera.getFitOrbit(o, 3, 0) : void 0;
    r && this.camera.setSceneRadius(r.radius);
    const a = this.config.cameraFov * Math.PI / 180, l = t / (2 * i * Math.tan(a / 2)), c = Math.max(l, (r == null ? void 0 : r.distance) ?? 0);
    return this.camera.setState({
      target: [s[0], s[1], (r == null ? void 0 : r.target[2]) ?? 0],
      distance: c,
      azimuth: 0,
      // looks down -z with +y up — the 2D orientation
      polar: Math.PI / 2
    }, this.canvasD3Selection), this._isCameraInitialized = !0, !0;
  }
  /**
   * Seeds the 2D zoom transform to reproduce the current 3D framing: the
   * camera's target projects to the screen center at the equivalent zoom
   * scale. Exact when the camera is in the top-down pose (e.g. after an
   * animated `setCameraState({ azimuth: 0, polar: Math.PI / 2 })`).
   */
  handOffFramingTo2D() {
    var a;
    const [e, t] = this.store.screenSize;
    if (!e || !t || !this._isCameraInitialized) return;
    const { target: i, distance: n } = this.camera.getState(), s = this.config.cameraFov * Math.PI / 180, o = t / (2 * n * Math.tan(s / 2)), r = this.zoomInstance.getTransform([i[0], i[1]], o);
    (a = this.canvasD3Selection) == null || a.call(this.zoomInstance.behavior.transform, r);
  }
  /**
   * Seeds the 3D camera the first time 3D mode and point data are both
   * available: places it at `cameraInitialPosition` when configured,
   * otherwise frames the data (2D data is framed in the `z = 0` plane).
   */
  maybeInitializeCamera() {
    if (this._isCameraInitialized || !this.store.is3D) return;
    const e = this.graph.pointPositions;
    if (!e || e.length === 0) return;
    const t = this.graph.pointDimensions;
    this._isCameraInitialized = !0;
    const { cameraInitialPosition: i, fitViewPadding: n } = this.config;
    i ? (this.camera.setEyePosition(i, e, t), this.canvasD3Selection && this.camera.reseedZoomState(this.canvasD3Selection)) : this.canvasD3Selection ? this.camera.fitToPositions(this.canvasD3Selection, e, t, n, 0) : this._isCameraInitialized = !1;
  }
  /**
   * Warns that a method is not supported in 3D mode.
   * @returns `true` when in 3D mode (the caller should bail out), `false` otherwise.
   */
  warnIf3D(e, t) {
    return this.store.is3D ? (console.warn(`cosmos.gl: \`${e}\` is not supported in 3D mode${t ? `; ${t}` : ""}`), !0) : !1;
  }
  /** Selects visible 3D points against a screen-space area. */
  _findPointsInScreenArea(e) {
    const t = this.getPointPositions({ dimensions: 3 }), i = this.graph.pointsNumber ?? 0, n = [];
    for (let s = 0; s < i; s += 1) {
      const o = s * 3, r = [t[o], t[o + 1], t[o + 2]];
      if (!r.every(Number.isFinite)) continue;
      const a = this.camera.project(r);
      Number.isFinite(a[0]) && Number.isFinite(a[1]) && e(a) && n.push(s);
    }
    return n;
  }
  /**
   * Ensures device is initialized before executing a method.
   * If device is not ready, queues the method to run after initialization.
   * @param callback - Function to execute once device is ready
   * @returns true if device was not ready and operation was queued, false if device is ready
   */
  ensureDevice(e) {
    return this.isReady ? !1 : (this.ready.then(() => {
      this._isDestroyed || e();
    }).catch((t) => {
      console.error("Device initialization failed", t);
    }), !0);
  }
  /**
   * Validates that a device has the required HTMLCanvasElement canvas context.
   * Cosmos requires an HTMLCanvasElement canvas context and does not support
   * OffscreenCanvas or compute-only devices.
   * @param device - The device to validate
   * @returns The validated canvas context (guaranteed to be non-null and HTMLCanvasElement type)
   * @throws Error if the device does not meet Cosmos requirements
   */
  validateDevice(e) {
    const t = e.canvasContext;
    if (t === null || t.type === "offscreen-canvas")
      throw new Error("Device must have an HTMLCanvasElement canvas context. OffscreenCanvas and compute-only devices are not supported.");
    return t;
  }
  /**
  * Updates and recreates the graph visualization based on pending changes.
  *
  * @param simulationAlpha - Optional alpha value to set. If not provided, keeps current alpha.
  */
  update(e = this.store.alpha, { animate: t = !1 } = {}) {
    !t && (this.transition.isActive || this.transition.isPending) && (this.transition.end(!0), this.transition.dequeueAll()), this.graph.update(), this.simulation.updateTextureSizes(), this.create(), this.initPrograms(), this.store.alpha = e;
  }
  /**
   * Re-heats the simulation when the user starts dragging a point, so the
   * surrounding points react to the drag instead of staying frozen: alpha is
   * raised to at least `simulationAlphaOnDrag` and a paused or settled
   * simulation is restarted (`start()` fires the usual callbacks).
   */
  reheatSimulationOnDragStart() {
    const e = this.config.simulationAlphaOnDrag ?? 0;
    !this.config.enableSimulation || e <= 0 || this.store.isSimulationRunning && this.store.alpha >= e || this.start(Math.max(this.store.alpha, e));
  }
  /**
   * Runs one step of the simulation (forces, position updates, alpha decay).
   * This is the core simulation logic that can be called by step() or during rendering.
   *
   * @param forceExecution - Controls whether to run the simulation step when paused.
   *   - If true: Always runs the simulation step, even when isSimulationRunning is false.
   *     Used by step() to allow manual stepping while the simulation is paused.
   *   - If false: Only runs if isSimulationRunning is true. Used during rendering
   *     to respect pause/unpause state.
   */
  runSimulationStep(e = !1) {
    const t = this.zoomInstance.shouldEnableSimulationDuringZoomOverride ?? this.config.enableSimulationDuringZoom;
    this.simulation.runSimulationStep(e, {
      blockedByInteraction: this.zoomInstance.isRunning && !t
    }) && this.markPickingBuffersStale();
  }
  initPrograms() {
    this._isDestroyed || !this.points || !this.lines || (this.simulation.initPrograms(), this.lines.initPrograms());
  }
  /**
   * Schedules a frame if none is pending. The RAF callback renders once and
   * reschedules only while `shouldKeepRendering()` — when the scene is static,
   * no frames run at all.
   */
  frame() {
    this._isDestroyed || this.isHeadless || !this.config.enableRenderLoop || this.requestAnimationFrameId || this.readbackWaitTimeoutId || !this.store.pointsTextureSize || !this.graph.pointsNumber && !this.graph.linksNumber || (this.requestAnimationFrameId = window.requestAnimationFrame((e) => {
      this.requestAnimationFrameId = 0, this.runFrame(e);
    }));
  }
  runFrame(e) {
    var s, o, r, a, l, c;
    if (this._isDestroyed) return;
    if ((((s = this.points) == null ? void 0 : s.isReadbackPending) ?? !1) || (((o = this.lines) == null ? void 0 : o.isPickReadbackPending) ?? !1) || (((r = this.simulation.clusters) == null ? void 0 : r.isCentroidReadbackPending) ?? !1)) {
      if (this.readbackWaitStartedAt || (this.readbackWaitStartedAt = e), e - this.readbackWaitStartedAt < di) {
        this.readbackWaitTimeoutId = window.setTimeout(() => {
          this.readbackWaitTimeoutId = 0, this.runFrame(performance.now());
        }, li);
        return;
      }
      (a = this.points) == null || a.cancelPendingReadbacks(), (l = this.lines) == null || l.discardPendingPick(), (c = this.simulation.clusters) == null || c.cancelCentroidReadback();
    }
    this.readbackWaitStartedAt = 0;
    const { store: { alpha: i, isSimulationRunning: n } } = this;
    i < he && n && this.end(), this.renderFrame(e), !this._isDestroyed && this.shouldKeepRendering() && this.frame();
  }
  /**
   * Request a redraw. No-op if a frame is already scheduled. All internal
   * events that can change visual state funnel through this.
   */
  requestRender(e = !0) {
    this._isDestroyed || (e && (this._isSceneRenderNeeded = !0), this.frame());
  }
  /**
   * Whether the loop must continue past the current frame — true while any
   * continuous activity can still change visual state.
   */
  shouldKeepRendering() {
    var e, t, i, n;
    return !this.hasResizeWakeup || this.fpsMonitor || this.store.isSimulationRunning || this.transition.isActive || this.dragInstance.isActive || this.zoomInstance.isRunning || this.camera.isRunning || (e = this.points) != null && e.isPickInFlight || (t = this.lines) != null && t.isPickInFlight || (i = this.points) != null && i.hasPendingTrackedReadback || (n = this.simulation.clusters) != null && n.hasPendingCentroidReadback ? !0 : this.hasPendingHoverWork();
  }
  /**
   * Whether findHoveredItem() still has work to do. Keeps the loop alive
   * through the hover throttle (up to MAX_HOVER_DETECTION_DELAY frames) until
   * detection actually executes — which updates _lastCheckedMouseX/Y and
   * consumes _shouldForceHoverDetection, turning this false.
   */
  hasPendingHoverWork() {
    if (!this._isPointerOnCanvas) return !1;
    if (this._shouldForceHoverDetection) return !0;
    const e = Math.abs(this._lastMouseX - this._lastCheckedMouseX), t = Math.abs(this._lastMouseY - this._lastCheckedMouseY);
    return e > Ce || t > Ce;
  }
  /**
   * Renders a single frame (the actual rendering logic).
   * This does NOT schedule the next frame.
   */
  renderFrame(e) {
    this.simulation.withExternalDeviceState(() => this.drawFrame(e));
  }
  drawFrame(e) {
    var f, p, m, g, v, x, k, b, I, A, w, R, _;
    if (this._isDestroyed || !this.store.pointsTextureSize) return;
    const t = e ?? performance.now();
    (f = this.fpsMonitor) == null || f.begin(), this.resizeCanvas(), (p = this.points) == null || p.resolveTrackedPositionsReadback(), (m = this.simulation.clusters) == null || m.resolveCentroidReadback(), this.camera.updateRotationInertia(t);
    const i = this.transition.isActiveFor(F.Positions), n = this.transition.isActiveFor(F.PointColors), s = this.transition.isActiveFor(F.PointSizes), o = this.transition.isActiveFor(F.PointStrokeColors), r = this.transition.isActiveFor(F.PointStrokeWidths), a = this.transition.isActiveFor(F.LinkColors), l = this.transition.isActiveFor(F.LinkWidths), c = this.transition.isActive;
    c && (this.transition.step(), i && ((g = this.points) == null || g.interpolatePosition(this.transition.progress), (v = this.points) == null || v.trackPoints(), this.markPickingBuffersStale())), (x = this.points) == null || x.setTransitionProgress(
      this.transition.progress,
      n,
      s,
      i,
      o,
      r
    ), (k = this.lines) == null || k.setTransitionProgress(this.transition.progress, a, l, i), this.dragInstance.isActive || (this.resolvePendingPick(), this.findHoveredItem());
    const d = this.store.isSimulationRunning;
    this.runSimulationStep(!1);
    const u = this._isSceneRenderNeeded || d || c || this.dragInstance.isActive || this.zoomInstance.isRunning || this.camera.isRunning || !!this.fpsMonitor;
    if (this.device) {
      if (u) {
        const O = this.store.backgroundColor ?? [0, 0, 0, 1], V = this.device.beginRenderPass({
          clearColor: O,
          clearDepth: 1,
          clearStencil: 0
        });
        this.drawToRenderPass(V), this.dragInstance.isActive && ((b = this.points) == null || b.swapFbo(), (I = this.points) == null || I.drag(), (A = this.points) == null || A.trackPoints(), this.markPickingBuffersStale()), V.end(), this._isSceneRenderNeeded = !1;
      }
      this.device.submit();
    }
    (w = this.points) == null || w.requestTrackedPositionsReadback(), (R = this.simulation.clusters) == null || R.requestCentroidReadback(), (_ = this.fpsMonitor) == null || _.end(t), this.currentEvent = void 0;
  }
  stopFrames() {
    this.requestAnimationFrameId && (window.cancelAnimationFrame(this.requestAnimationFrameId), this.requestAnimationFrameId = 0), this.readbackWaitTimeoutId && (window.clearTimeout(this.readbackWaitTimeoutId), this.readbackWaitTimeoutId = 0), this.readbackWaitStartedAt = 0;
  }
  /**
   * Called automatically when simulation completes (alpha < ALPHA_MIN).
   * Rendering continues after this is called (for rendering/interaction).
   */
  end() {
    var e, t;
    this.store.isSimulationRunning = !1, this.store.simulationProgress = 1, (t = (e = this.config).onSimulationEnd) == null || t.call(e), this._shouldForceHoverDetection = !0;
  }
  onClick(e) {
    var t, i, n, s, o, r, a, l, c, d;
    if (this._shouldSuppressNextClick) {
      this._shouldSuppressNextClick = !1;
      return;
    }
    (s = (n = this.config).onClick) == null || s.call(
      n,
      (t = this.store.hoveredPoint) == null ? void 0 : t.index,
      (i = this.store.hoveredPoint) == null ? void 0 : i.position,
      e
    ), this.store.hoveredPoint ? (r = (o = this.config).onPointClick) == null || r.call(
      o,
      this.store.hoveredPoint.index,
      this.store.hoveredPoint.position,
      e
    ) : this.store.hoveredLinkIndex !== void 0 ? (l = (a = this.config).onLinkClick) == null || l.call(
      a,
      this.store.hoveredLinkIndex,
      e
    ) : (d = (c = this.config).onBackgroundClick) == null || d.call(
      c,
      e
    );
  }
  updateMousePosition(e) {
    if (!e) return;
    const t = e.offsetX ?? e.x, i = e.offsetY ?? e.y;
    t === void 0 || i === void 0 || (this.store.is3D ? this.dragInstance.isActive && this.store.dragPlanePoint3D && (this.store.mousePosition3D = this.camera.unprojectOnPlane([t, i], this.store.dragPlanePoint3D)) : this.store.mousePosition = this.zoomInstance.convertScreenToSpacePosition([t, i]), this.store.screenMousePosition = [t, this.store.screenSize[1] - i]);
  }
  onContextMenu(e) {
    e.preventDefault(), this.cancelLongPress(), this._shouldSuppressNextClick = !0, this.fireContextMenu(e);
  }
  /** Clear the pending touch/pen long-press timer, if any. */
  cancelLongPress() {
    this._longPressTimerId !== void 0 && (window.clearTimeout(this._longPressTimerId), this._longPressTimerId = void 0);
  }
  /**
   * Dispatch the contextmenu callback chain — shared between the desktop
   * `contextmenu` handler and the touch/pen long-press timer.
   */
  fireContextMenu(e) {
    var t, i, n, s, o, r, a, l, c, d;
    (s = (n = this.config).onContextMenu) == null || s.call(
      n,
      (t = this.store.hoveredPoint) == null ? void 0 : t.index,
      (i = this.store.hoveredPoint) == null ? void 0 : i.position,
      e
    ), this.store.hoveredPoint ? (r = (o = this.config).onPointContextMenu) == null || r.call(
      o,
      this.store.hoveredPoint.index,
      this.store.hoveredPoint.position,
      e
    ) : this.store.hoveredLinkIndex !== void 0 ? (l = (a = this.config).onLinkContextMenu) == null || l.call(
      a,
      this.store.hoveredLinkIndex,
      e
    ) : (d = (c = this.config).onBackgroundContextMenu) == null || d.call(
      c,
      e
    );
  }
  resizeCanvas(e = !1) {
    var o, r, a, l, c, d, u, f;
    if (this._isDestroyed || this.isHeadless) return;
    const t = this.canvas.clientWidth, i = this.canvas.clientHeight, [n, s] = this.store.screenSize;
    if (e || n !== t || s !== i) {
      if (this.store.is3D)
        this.store.updateScreenSize(t, i), this.camera.setViewport(t, i), (o = this.points) == null || o.updateSampledPointsGrid(), (r = this.lines) == null || r.updateSampledLinksGrid();
      else {
        const { k: p } = this.zoomInstance.eventTransform, m = Z(n, s, this.config.viewPadding), g = this.zoomInstance.convertScreenToSpacePosition([m.centerX, m.centerY]);
        this.store.updateScreenSize(t, i), (a = this.canvasD3Selection) == null || a.call(this.zoomInstance.behavior.transform, this.zoomInstance.getTransform(g, p)), (l = this.points) == null || l.updateSampledPointsGrid(), (c = this.lines) == null || c.updateSampledLinksGrid();
      }
      this.store.isLinkHoveringEnabled && ((d = this.lines) == null || d.updateLinkIndexFbo()), this.markPickingBuffersStale(), this._isSceneRenderNeeded = !0, (f = (u = this.config).onResize) == null || f.call(u, t, i);
    }
  }
  updateZoomDragBehaviors() {
    var t, i, n, s, o, r, a, l;
    if ((this.store.is3D ? this.camera.behavior : this.zoomInstance.behavior).filter(this.config.enableZoom ? Nt : ts), this.store.is3D) {
      this.config.enableDrag ? (t = this.canvasD3Selection) == null || t.call(this.dragInstance.behavior) : (i = this.canvasD3Selection) == null || i.call(this.dragInstance.behavior).on(".drag", null), this.config.enableZoom ? (n = this.canvasD3Selection) == null || n.call(this.camera.behavior) : (s = this.canvasD3Selection) == null || s.call(this.camera.behavior).on("wheel.zoom", null).on("dblclick.zoom", null), this.updateCanvasTouchAction();
      return;
    }
    this.config.enableDrag ? (o = this.canvasD3Selection) == null || o.call(this.dragInstance.behavior) : (r = this.canvasD3Selection) == null || r.call(this.dragInstance.behavior).on(".drag", null), this.config.enableZoom ? (a = this.canvasD3Selection) == null || a.call(this.zoomInstance.behavior) : (l = this.canvasD3Selection) == null || l.call(this.zoomInstance.behavior).on("wheel.zoom", null).on("dblclick.zoom", null), this.updateCanvasTouchAction();
  }
  /**
   * Only steal touch gestures when cosmos uses them. With both flags off
   * the page can scroll over the canvas.
   */
  updateCanvasTouchAction() {
    this.isHeadless || (this.canvas.style.touchAction = this.config.enableDrag || this.config.enableZoom || this.store.is3D ? "none" : "");
  }
  findHoveredItem(e = !1) {
    var o, r, a, l;
    if (this._isDestroyed || !e && !this._isPointerOnCanvas || !e && (this.zoomInstance.isRunning || this.camera.isRunning) || this.transition.isActiveFor(F.PointSizes)) return;
    if (!e && this._findHoveredItemExecutionCount < hi) {
      this._findHoveredItemExecutionCount += 1;
      return;
    }
    const t = Math.abs(this._lastMouseX - this._lastCheckedMouseX), i = Math.abs(this._lastMouseY - this._lastCheckedMouseY), n = t > Ce || i > Ce;
    if (!e && !n && !this._shouldForceHoverDetection)
      return;
    this.updatePickingBufferStaleness();
    const s = !!this.graph.linksNumber && this.store.isLinkHoveringEnabled;
    if (e) {
      (o = this.points) == null || o.discardPendingPick(), (r = this.lines) == null || r.discardPendingPick();
      const c = ((a = this.points) == null ? void 0 : a.pickPointSync()) ?? null;
      let d;
      !c && s && (d = ((l = this.lines) == null ? void 0 : l.pickLinkSync()) ?? null), this.processHoverResult(c, d);
    } else {
      const c = this.points ? this.points.requestPickPoint() : !0, d = s && this.lines ? this.lines.requestPickLink() : !0;
      if (!c || !d) return;
    }
    this._findHoveredItemExecutionCount = 0, this._lastCheckedMouseX = this._lastMouseX, this._lastCheckedMouseY = this._lastMouseY, this._shouldForceHoverDetection = !1;
  }
  /** Marks both picking buffers stale when the view transform changed since the last check. */
  updatePickingBufferStaleness() {
    const e = this.store.transformationMatrix4x4;
    let t = this._lastPickingMatrix.length !== e.length;
    if (!t) {
      for (const [i, n] of e.entries())
        if (n !== this._lastPickingMatrix[i]) {
          t = !0;
          break;
        }
    }
    t && (this._lastPickingMatrix = Array.from(e), this.markPickingBuffersStale());
  }
  /**
   * Marks the point and link picking buffers stale — the scene they were
   * rasterized from (positions, sizes/widths, status, view transform) changed.
   */
  markPickingBuffersStale() {
    this.points && (this.points.isPickingBufferStale = !0), this.lines && (this.lines.isLinkIndexBufferStale = !0);
  }
  /** Applies the results of async picks once the GPU readbacks complete. */
  resolvePendingPick() {
    var i, n;
    const e = (i = this.points) == null ? void 0 : i.takePickResult(), t = (n = this.lines) == null ? void 0 : n.takePickLinkResult();
    e === void 0 && t === void 0 || this._isPointerOnCanvas && this.processHoverResult(e, t) && (this._isSceneRenderNeeded = !0);
  }
  /**
   * Applies point and link pick results and fires the hover callbacks —
   * `undefined` for either means "no new information, keep the current state".
   * On the async path the pointer event that triggered the picks is already
   * gone, so `currentEvent` may be undefined — same as for detections forced
   * without a fresh event.
   */
  processHoverResult(e, t) {
    var s, o, r, a, l, c, d, u, f, p;
    if (this._isDestroyed) return !1;
    const i = e === void 0 ? { mouseover: !1, mouseout: !1 } : this.applyPickedPoint(e);
    let n = { mouseover: !1, mouseout: !1 };
    if (this.graph.linksNumber && this.store.isLinkHoveringEnabled ? this.store.hoveredPoint ? n = this.applyPickedLink(null) : t !== void 0 && (n = this.applyPickedLink(t)) : this.store.hoveredLinkIndex !== void 0 && (n = this.applyPickedLink(null)), i.mouseout && ((o = (s = this.config).onPointMouseOut) == null || o.call(s, this.currentEvent)), n.mouseout && ((a = (r = this.config).onLinkMouseOut) == null || a.call(r, this.currentEvent)), i.mouseover && this.store.hoveredPoint) {
      const m = this.store.hoveredPoint.index;
      (u = (d = this.config).onPointMouseOver) == null || u.call(
        d,
        this.store.hoveredPoint.index,
        this.store.hoveredPoint.position,
        this.currentEvent,
        ((l = this.store.highlightedPointSet) == null ? void 0 : l.has(m)) ?? !1,
        ((c = this.store.outlinedPointSet) == null ? void 0 : c.has(m)) ?? !1
      );
    }
    return n.mouseover && this.store.hoveredLinkIndex !== void 0 && ((p = (f = this.config).onLinkMouseOver) == null || p.call(f, this.store.hoveredLinkIndex)), this.updateCanvasCursor(), i.mouseover || i.mouseout || n.mouseover || n.mouseout;
  }
  /** Applies a picked point to the store. Returns flags for deferred callback firing. */
  applyPickedPoint(e) {
    let t = !1, i = !1;
    return e && e.index >= (this.graph.pointsNumber ?? 0) && (e = null), e ? ((this.store.hoveredPoint === void 0 || this.store.hoveredPoint.index !== e.index) && (t = !0), this.store.hoveredPoint = e) : (this.store.hoveredPoint && (i = !0), this.store.hoveredPoint = void 0), { mouseover: t, mouseout: i };
  }
  /** Applies a picked link to the store. Returns flags for deferred callback firing. */
  applyPickedLink(e) {
    let t = !1, i = !1;
    return e !== null && e >= (this.graph.linksNumber ?? 0) && (e = null), e !== null ? (this.store.hoveredLinkIndex !== e && (t = !0), this.store.hoveredLinkIndex = e) : (this.store.hoveredLinkIndex !== void 0 && (i = !0), this.store.hoveredLinkIndex = void 0), (t || i) && this.lines && (this.lines.isLinkIndexBufferStale = !0), { mouseover: t, mouseout: i };
  }
  updateCanvasCursor() {
    const { hoveredPointCursor: e, hoveredLinkCursor: t } = this.config;
    this.dragInstance.isActive ? X(this.canvas).style("cursor", "grabbing") : this.store.hoveredPoint ? !this.config.enableDrag || this.store.isSpaceKeyPressed ? X(this.canvas).style("cursor", e) : X(this.canvas).style("cursor", "grab") : this.store.isLinkHoveringEnabled && this.store.hoveredLinkIndex !== void 0 ? X(this.canvas).style("cursor", t) : X(this.canvas).style("cursor", null);
  }
  addAttribution() {
    var e;
    this.config.attribution && (this.attributionDivElement = document.createElement("div"), this.attributionDivElement.style.cssText = `
      user-select: none;
      position: absolute;
      bottom: 0;
      right: 0;
      color: var(--cosmosgl-attribution-color);
      margin: 0 0.6rem 0.6rem 0;
      font-size: 0.7rem;
      font-family: inherit;
    `, this.attributionDivElement.innerHTML = vi(this.config.attribution, {
      ALLOWED_TAGS: ["a", "b", "i", "em", "strong", "span", "div", "p", "br", "img"],
      ALLOWED_ATTR: ["href", "target", "class", "id", "style", "src", "alt", "title"]
    }), (e = this.store.div) == null || e.appendChild(this.attributionDivElement));
  }
}
export {
  Ie as EDGE_RAMP_PX,
  Ae as EXIT_DEFAULT_COLOR_CHANNEL,
  Ve as EXIT_DEFAULT_SIZE,
  Ss as Graph,
  Jn as GraphSimulation,
  At as LinkStyle,
  Be as POINT_RING_SCALE,
  Rt as PointShape,
  bi as PointStrokeShade,
  We as RepulsionQuality,
  Lt as TransitionEasing,
  j as clamp,
  E as defaultConfigValues,
  et as extractIndicesFromPixels,
  ki as focusedPointRingOpacity,
  gi as generateRandomId,
  Oe as getMaxPointSize,
  q as getRgbaColor,
  Z as getViewViewport,
  yi as hoveredPointRingOpacity,
  pi as isAClassInstance,
  It as isArray,
  ui as isFunction,
  J as isNumber,
  fi as isObject,
  xs as isPlainObject,
  ie as isPointAbsent,
  N as readPixels,
  mi as rgbToBrightness,
  vi as sanitizeHtml
};
