import type { CubismModel } from "@framework/model/cubismmodel";

// On the native open and buttoned coats the inward pose overlaps Inner_coat.
// Keep every wrist below its cuff. Let Cubism handle the reordered meshes
// normally, including clipping, culling and opacity. Never write Core memory.
function reorderAbove(ids: readonly string[], orders: Int32Array, anchor: RegExp, moves: RegExp, missing: string) {
  const front = Math.max(...ids.map((id, i) => anchor.test(id) ? orders[i] : -1));
  if (front < 0) throw new Error(missing);
  const key = Array.from(orders, (order, i) => moves.test(ids[i] ?? "") && order < front
    ? front + (order + 1) / (orders.length + 1) : order);
  const result = new Int32Array(orders.length);
  Array.from(orders.keys()).sort((a, b) => key[a] - key[b]).forEach((i, rank) => { result[i] = rank; });
  return result;
}

export function coatOrder(ids: readonly string[], orders: Int32Array) {
  // Keep the full elbow in front of the lapel. Moving just the forearm
  // leaves a horizontal edge where the open coat covers the upper sleeve.
  return reorderAbove(
    ids,
    orders,
    /^Inner_coat_[LR]$/,
    /^(Sleeve_bridge|Jacket|Lower_sheen|Wrist_skin|Palm|Little|Middle|Ring|Thumb|Index|Cuff_cast|Cuff_inside|Sleeve_lower|Wrist_cuff|Rib_light|Cuff_light)_[LR]$/,
    "Missing native front coat panels"
  );
}

// On Holly the inward resting pose brings the hands and fur cuffs across the
// coat skirt. Place them above Coat_skirt/Snow_hem while keeping Velvet_bodice,
// belt and fur lapels in front of the upper sleeve.
export function hollyOrder(ids: readonly string[], orders: Int32Array) {
  return reorderAbove(
    ids,
    orders,
    /^(Coat_skirt|Snow_hem)$/,
    /^(Velvet_sleeve|Elbow_pleats|Fur_cuff|Wrist_skin|Palm|Little|Middle|Ring|Thumb|Index)_[LR]$/,
    "Missing Holly coat skirt panels"
  );
}

function patchRenderOrder(model: CubismModel, compute: (ids: readonly string[], orders: Int32Array) => Int32Array) {
  const original = model.getRenderOrders;
  const ids = model.getModel().drawables.ids;
  let previous = original.call(model).slice();
  let adjusted = compute(ids, previous);
  model.getRenderOrders = () => {
    const input = original.call(model);
    for (let i = 0; i < input.length; i++) {
      if (previous[i] === input[i]) continue;
      previous = input.slice();
      adjusted = compute(ids, previous);
      break;
    }
    return adjusted;
  };
  return () => { model.getRenderOrders = original; };
}

export function fitNativeCoat(model: CubismModel) {
  return patchRenderOrder(model, coatOrder);
}

export function fitHollyCoat(model: CubismModel) {
  return patchRenderOrder(model, hollyOrder);
}
