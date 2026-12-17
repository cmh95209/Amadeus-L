// Garment pieces in thousandths of the native canvas width. The origin is
// the center of the collar. The atlas is rasterized once per WebGL context.
export const size = 2048;
export const density = 1.38;
export const pieces = {
  back:   { origin: 855,  left: -280, right: 280, top: 228, bottom: 1150 },
  front:  { origin: 286,  left: -280, right: 280, top: -44, bottom: 1150 },
  sleeve: { origin: 1030, left: 114,  right: 372, top: 0, bottom: 748 },
} as const;

export function coatAtlas() {
  const atlas = document.createElement("canvas");
  atlas.width = atlas.height = size;
  const c = atlas.getContext("2d");
  if (!c) throw new Error("Canvas 2D is unavailable");
  const ink = "#493e48", edge = "#736e7b", seam = "#9895a3";
  type Paint = string | CanvasGradient;
  const path = (d: string, fill?: Paint, stroke?: string, width = 1.3) => {
    const shape = new Path2D(d);
    if (fill) { c.fillStyle = fill; c.fill(shape); }
    if (stroke) { c.strokeStyle = stroke; c.lineWidth = width; c.stroke(shape); }
  };
  const line = (d: string, color = seam, width = 1.3) => path(d, undefined, color, width);
  const wash = (x: number, y: number, a: number, b: number, ...colors: string[]) => {
    const g = c.createLinearGradient(x, y, a, b);
    colors.forEach((color, i) => g.addColorStop(i / (colors.length - 1), color));
    return g;
  };
  const dot = (x: number, y: number, r: number, fill: Paint, stroke?: string, width = 1) => {
    c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.fillStyle = fill; c.fill();
    if (stroke) { c.lineWidth = width; c.strokeStyle = stroke; c.stroke(); }
  };
  c.scale(density, density);
  c.lineCap = "round";
  c.lineJoin = "round";
  c.translate(0, 50);
  c.save();
  c.translate(pieces.back.origin, 0);
  path("M-171 269 Q-200 620 -251 1087 Q-139 1116 -17 1104 L0 1048 L15 1104 Q148 1115 251 1087 Q214 676 171 269Z",
    wash(-242, 700, 249, 710, "#787485", "#a39eac", "#878896", "#a4a5b3", "#737483"), ink, 2.7);
  line("M-237 1079 Q-120 1103 -26 1094 M26 1094 Q120 1103 237 1079", "#c4c4cb", 2);
  c.restore();

  // The two fronts share a cut. Closures, pens, patch pockets and lighting differ.
  for (const side of [1, -1]) {
    c.save(); c.translate(pieces.front.origin, 0); c.scale(side, 1);
    const silhouette = "M54 -6 L93 8 Q115 15 156 29 Q187 37 190 56 C208 149 165 225 157 292 Q147 367 165 425 C192 530 212 650 221 776 Q236 946 264 1105 Q217 1124 149 1110 Q124 1050 117 986 C106 912 102 788 94 679 Q80 527 66 450 C56 390 56 320 50 268 Q42 177 54 112Z";
    path(silhouette, wash(49, 427, 211, 404, "#e8e8f0", "#fbfcfd", side > 0 ? "#e7eaf0" : "#f5f5f8", "#c7ccda"), ink, 2.65);
    c.save(); c.clip(new Path2D(silhouette));
    path("M151 42 Q140 87 152 146 L124 213 Q152 196 146 174 L137 274 Q131 306 149 346 Q135 363 130 376 L153 364 Q134 393 138 412 L156 397 Q168 461 164 542 Q168 664 194 799 L175 739 Q199 892 214 970 L237 1126 L288 1130 L223 37Z",
      wash(143, 92, 176, 1072, "#8a8c9f99", "#9095ad8f", "#a3aabd80"));
    path("M53 704 C117 771 110 982 166 1108 L198 1117 Q161 1075 151 1008 C136 954 130 836 116 803 L141 866 Q111 735 82 607Z", "#c6cbda96");
    path("M103 744 Q122 807 141 844 Q113 697 104 556 L91 462 Q85 427 90 388 Q84 369 87 337 L54 252 L66 486Z", "#ffffff99");
    path("M162 166 Q126 243 126 284 L137 255 L133 298 Q160 271 173 209Z", "#b2b5c45e");
    line("M129 128 Q177 203 146 304 Q141 324 152 349 M156 432 Q195 634 198 769 Q206 884 225 978", "#9394a361", 1.8);
    line("M54 168 Q61 324 74 444 C101 616 100 809 123 976 Q135 1075 157 1111 M149 1101 Q207 1113 259 1096", "#9397a7", 1.15);
    path("M44 36 L87 90 L143 159 L96 286 L60 394 L60 275Z", "#7d829759");
    path("M69 57 L134 152 L75 349 Q99 212 112 156Z", "#9194a779");
    c.restore();

    // Notched lapel and collar stand.
    path("M52 -15 Q77 -6 89 7 L124 88 L94 94 L135 132 Q102 215 65 358 C69 266 54 223 47 159 Q38 67 52 -15Z",
      wash(49, 118, 137, 142, "#d7dbe6", "#f9fbff", "#fcfcfc"), edge, 2.1);
    path("M52 -15 Q64 -4 88 8 L120 85 L90 92 L54 45Z", "#ffffff99");
    path("M51 9 Q54 82 71 157 L64 249 L49 165 Q37 96 51 9Z", "#b3b8c969");
    path("M70 315 Q102 206 129 135 Q91 200 70 315Z", "#c1c7d847");
    line("M54 -8 Q79 31 85 87 L95 94 M87 99 L127 134 Q97 218 81 271", "#a1a2af", 1.25);
    line("M54 -15 Q44 17 45 80 Q45 166 59 212", ink, 2.15);
    // Lower pocket and its narrow stitched welt.
    path("M117 568 L190 550 L199 665 L141 685 Q131 684 129 667Z", "#898ea854");
    path("M111 561 L188 546 L197 659 Q196 665 188 666 L138 675 Q126 676 124 663Z",
      wash(108, 579, 199, 566, "#f6f7fc", "#e6e9f0", "#c3c9d8"), edge, 1.55);
    line("M115 572 L188 556 M120 575 L130 658 Q131 670 139 669 L190 660", "#a2a6b5", 1);
    path("M110 558 L187 543 L190 554 L112 569Z", "#f8faff", edge, 1.45);
    line("M112 558 L187 543", "#676575", 2);
    if (side > 0) {
      // Left breast pocket, with two pens.
      path("M98 238 L150 230 L148 312 L123 321 L97 313Z", "#999daf80");
      path("M114 250 L109 191 Q112 185 118 190 L122 247Z", "#30465a", ink, 1.45);
      path("M129 247 L126 201 Q131 197 135 200 L136 246Z", "#863933", ink, 1.2);
      line("M112 196 L117 195 M129 204 L134 204", "#e0bd7c", 2.5);
      path("M97 237 L150 231 L147 308 L120 315 L96 308Z", wash(91, 271, 152, 276, "#f5f7fc", "#d4dae6"), edge, 1.45);
      line("M98 244 L148 238 M101 307 L120 311 L142 305", "#9ca5b8", 1.15);
      line("M117 226 L119 257", "#303948", 3.7);
      line("M117 226 L119 255", "#e3e8f4", 1.35);
    }
    for (const [x, y] of [[80, 378], [92, 506], [107, 636], [119, 766]]) {
      if (side > 0) line("M"+(x-4)+" "+y+"l10 -1", "#797a8b", 2.9);
      else {
        dot(x+1.4, y+2, 7.2, "#9295a8");
        dot(x, y, 6.2, "#e9ecf2", "#6c6e81", 1.25);
        dot(x, y, 4.6, "#c6ccd8", "#ffffff", 0.9);
        dot(x-1.4, y-1, 1, ink); dot(x+1.4, y+1, 1, ink);
      }
    }
    c.restore();
  }
  // Each sleeve uses a separate deforming mesh. The cuff overlaps the wrist.
  c.save(); c.translate(pieces.sleeve.origin, 0);
  const sleeve = "M144 30 Q165 25 181 40 Q204 65 211 124 Q216 173 232 214 C249 272 258 321 271 370 Q276 389 277 405 Q279 420 284 437 C302 499 319 575 339 640 Q351 658 345 673 L351 695 Q326 714 272 717 L261 692 Q250 685 251 661 L241 642 C226 584 209 514 204 469 Q199 442 199 426 Q200 411 197 399 C190 363 185 331 179 306 Q159 250 144 173 Q132 91 144 30Z";
  path(sleeve, wash(171, 420, 284, 395, "#b8c0d1", "#e7ebf2", "#fafbff", "#e2e6ef"), ink, 2.6);
  c.save(); c.clip(new Path2D(sleeve));
  path("M135 15 Q181 41 169 179 L199 245 L176 222 C194 265 211 329 215 373 Q216 391 223 400 L216 397 Q211 420 224 448 L218 442 Q219 473 238 535 L259 586 L243 558 Q263 629 280 653 L263 650 Q273 676 301 716 L238 712 L98 100Z", "#abb1c692");
  path("M146 40 Q179 35 197 106 C192 132 206 188 211 213 Q194 188 189 147 Q181 78 146 40Z", "#ffffff99");
  path("M214 260 Q242 290 259 365 Q243 345 214 260Z M226 456 Q245 461 259 455 L249 469 Q265 536 309 630 Q265 567 226 456Z", "#ffffff92");
  path("M279 366 Q266 391 228 406 Q261 400 279 383 Z M197 398 Q205 411 238 421 Q216 420 200 412 Z M281 408 Q248 423 236 447 Q254 427 284 422 Z", "#a0a9bf63");
  path("M251 646 L284 673 L322 647 L308 665 L347 652 L341 673 L264 696Z", "#a1a8bd91");
  line("M273 377 Q266 390 245 398 M202 405 Q208 411 220 415 M279 414 Q263 419 252 428", "#777e9557", 1.45);
  line("M260 661 L281 677 M317 664 L338 655", "#7f859687", 1.7);
  c.restore();
  path("M258 682 Q296 684 345 662 L355 696 Q332 713 272 721Z", wash(277, 708, 342, 675, "#c9d0df", "#f9faff", "#d5dce6"), ink, 2.2);
  line("M263 688 Q305 687 345 668 M274 715 Q318 711 351 692", "#a3a9b9", 1.15);
  dot(281, 700, 5.2, "#f8faff", "#686b81", 1.3);
  dot(281, 700, 1.5, "#7e859b");
  c.restore();
  return atlas;
}
