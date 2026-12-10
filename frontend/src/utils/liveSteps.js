// Folds the agent's live events into a list the UI can show.
export function reduceLive(state, ev) {
  const items = [...(state?.items || [])];
  if (ev.type === "thinking") return { items, thinking: ev.text };
  if (ev.type === "tool") {
    const prev = items[ev.i] || {};
    items[ev.i] = ev.state === "done"
      ? { ...prev, done: true, icon: ev.step.icon, text: ev.step.title, detail: ev.step.detail, kind: ev.step.kind }
      : { ...prev, done: false, icon: ev.icon, text: ev.text };
    return { items, thinking: ev.state === "running" ? null : state?.thinking };
  }
  return state || { items: [] };
}
