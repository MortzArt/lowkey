import { device } from "@shared/device";

/** A display element as the firmware takes it. */
export type Element = Record<string, unknown> & { id: string };

export const errorText = (err: unknown) => (err instanceof Error ? err.message : String(err));

/**
 * Sends only what changed since the last frame and clears what is gone. One frame at a time; a frame asked for
 * meanwhile replaces any frame still waiting.
 */
export function createScreen(app: string) {
  const shown = new Map<string, string>();
  let busy = false;
  let next: { elements: Element[]; led?: string } | null = null;
  /** Set after a short Back: firmware 1.3.1 has cleared the screen by then, 1.5.1 has not. Either way, start clean. */
  let stale = false;

  async function clearAll(): Promise<void> {
    // Refused (409) on 1.5.1 while a BUSY or CUSTOM timer runs: the draw that follows still goes ahead.
    await device.DisplayClear({ application_name: app }).catch((err: unknown) => console.error(`${app}: clear: ${errorText(err)}`));
  }

  function draw(elements: Element[], led?: string) {
    const request = { application_name: app, priority: 50, elements, ...(led ? { led_notification_color: led } : {}) };
    // busy-lib's types are stricter about optional fields than the firmware; these shapes follow the firmware.
    return device.DisplayDraw(request as never);
  }

  async function send(elements: Element[], led?: string): Promise<void> {
    if (stale) {
      stale = false;
      shown.clear();
      await clearAll();
    }
    const changed = elements.filter((e) => shown.get(e.id) !== JSON.stringify(e));
    const present = new Set(elements.map((e) => e.id));
    const gone = [...shown.keys()].filter((id) => !present.has(id));
    if (led && changed.length === 0 && elements.length > 0) changed.push(elements[0]!);
    try {
      if (gone.length > 0) await device.DisplayClear({ application_name: app, element_ids: gone });
      if (changed.length > 0) await draw(changed, led);
    } catch (err) {
      // The screen is not what was sent (an id already gone, say): start from a clean one.
      console.error(`${app}: redrawing everything: ${errorText(err)}`);
      await clearAll();
      await draw(elements, led);
    }
    shown.clear();
    for (const e of elements) shown.set(e.id, JSON.stringify(e));
  }

  return {
    async show(elements: Element[], led?: string): Promise<void> {
      next = { elements, led: led ?? next?.led };
      if (busy) return;
      busy = true;
      while (next) {
        const frame: { elements: Element[]; led?: string } = next;
        next = null;
        await send(frame.elements, frame.led).catch((err: unknown) => console.error(`${app}: ${errorText(err)}`));
      }
      busy = false;
    },
    /** The next frame clears the screen and sends every element again. */
    reset(): void {
      stale = true;
    },
  };
}

export const text = (id: string, value: string, font: string, color: string, x: number, y: number, extra: object = {}): Element => ({
  id,
  type: "text",
  text: value,
  font,
  color,
  x,
  y,
  align: "top_left",
  ...extra,
});

export const rect = (id: string, x: number, y: number, width: number, height: number, color: string, extra: object = {}): Element => ({
  id,
  type: "rectangle",
  x,
  y,
  width,
  height,
  fill: "solid",
  fill_colors: [color],
  border_width: 0,
  ...extra,
});

/** Counts down to `at` (ms) by itself, in the firmware's small digits. */

/** A date as YYYYMMDD, the key of a day. */
export const dayKey = (d: Date) => `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;

/** Minutes since midnight of "HH:MM"; -1 when it isn't a time. */
export function minuteOf(hhmm: unknown): number {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm ?? ""));
  return m ? Number(m[1]) * 60 + Number(m[2]) : -1;
}
