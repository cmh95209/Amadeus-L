import type { CubismModel } from "@framework/model/cubismmodel";

// On the native open and buttoned coats the inward pose overlaps Inner_coat.
// Keep every wrist below its cuff. Let Cubism handle the reordered meshes
// normally, including clipping, culling and opacity. Never write Core memory.
export function coatOrder(ids: readonly string[], orders: Int32Array) {
  const front = Math.max(...ids.map((id, i) => /^Inner_coat_[LR]$/.test(id) ? orders[i] : -1));
  if (front < 0) throw new Error("Missing native front coat panels");
  // Keep the full elbow in front of the lapel. Moving just the forearm
  // leaves a horizontal edge where the open coat covers the upper sleeve.
  const moves = /^(Sleeve_bridge|Jacket|Lower_sheen|Wrist_skin|Palm|Little|Middle|Ring|Thumb|Index|Cuff_cast|Cuff_inside|Sleeve_lower|Wrist_cuff|Rib_light|Cuff_light)_[LR]$/;
  const key = Array.from(orders, (order, i) => moves.test(ids[i] ?? "") && order < front
    ? front + (order + 1) / (orders.length + 1) : order);
  const result = new Int32Array(orders.length);
  Array.from(orders.keys()).sort((a, b) => key[a] - key[b]).forEach((i, rank) => { result[i] = rank; });
  return result;
}

export function fitNativeCoat(model: CubismModel) {
  const original = model.getRenderOrders;
  const ids = model.getModel().drawables.ids;
  let previous = original.call(model).slice();
  let adjusted = coatOrder(ids, previous);
  model.getRenderOrders = () => {
    const input = original.call(model);
    for (let i = 0; i < input.length; i++) {
      if (previous[i] === input[i]) continue;
      previous = input.slice();
      adjusted = coatOrder(ids, previous);
      break;
    }
    return adjusted;
  };
  return () => { model.getRenderOrders = original; };
}
