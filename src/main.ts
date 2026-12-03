import { device } from "@shared/device";
import { loadValues, type SettingsValues } from "@shared/settings";
import manifest from "./appmeta/manifest.json";
import { createScreen, dayKey, errorText, minuteOf, rect, text, type Element } from "./screen";

/** The name the app draws under; the device clears elements by this id. */
const APP = manifest.id;

const WHITE = "#FFFFFFFF";
const GRAY = "#8A8F9CFF";
/** A bar or dot that has gone by. */
const DARK = "#2A2D35FF";
/** The words stay discreet: colleagues can see the front display. */
const COLOR = { hold: "#FFB347FF", rest: "#5EE0C8FF", quick: "#FF8FC8FF", calm: "#9AB8FFFF" };

/**
 * The programme (NHS, POGP, Mayo Clinic, Cleveland Clinic; see docs/index.html): slow holds, each followed by a rest
 * at least as long, then quick 1 s lifts. Level 1 is the gentle start; move up when every rep feels controlled.
 */
const LEVELS = [
  { hold: 3, rest: 5, reps: 8, quick: 5 },
  { hold: 5, rest: 5, reps: 10, quick: 8 },
  { hold: 8, rest: 8, reps: 10, quick: 10 },
  { hold: 10, rest: 10, reps: 10, quick: 10 },
] as const;
type Level = (typeof LEVELS)[number];

/** Rounds a day the bar suggests: three, as the NHS and NICE advise. */
const DAILY = 3;
/** A quick lift: about 1 s up, 2 s down (the `flick` section of animations/lowkey.anim lasts exactly this). */
const QUICK_MS = 3000;
/** The rise and fall sections of animations/lowkey.anim (tools/make_art.py). */
const TURN_MS = 480;
const DONE_MS = 1600;
/** A reminder nobody answers goes quiet after this. */
const REMIND_MS = 10 * 60000;

const SOUND = {
  lift: "sounds/knock.snd",
  release: "sounds/release.snd",
  tick: "sounds/tick.snd",
  done: "sounds/done.snd",
  nudge: "sounds/nudge.snd",
};

type Settings = { remind: boolean; times: number[]; sound: boolean; tick: boolean };

function readSettings(values: SettingsValues | null): Settings {
  const times = [values?.remind_1 ?? "10:00", values?.remind_2 ?? "13:30", values?.remind_3 ?? "16:30"].map(minuteOf).filter((m) => m >= 0);
  return { remind: values?.remind !== false, times: times.sort((a, b) => a - b), sound: values?.sound !== false, tick: values?.tick === true };
}

/** One timed part of a round. */
type Step =
  | { kind: "ready"; ms: number; n: number }
  | { kind: "hold"; ms: number; rep: number; of: number }
  | { kind: "rest"; ms: number; rep: number; of: number }
  | { kind: "quick"; ms: number; rep: number; of: number };

function plan(level: Level): Step[] {
  const steps: Step[] = [3, 2, 1].map((n) => ({ kind: "ready", ms: 1000, n }));
  for (let rep = 1; rep <= level.reps; rep++) {
    steps.push({ kind: "hold", ms: level.hold * 1000, rep, of: level.reps });
    steps.push({ kind: "rest", ms: level.rest * 1000, rep, of: level.reps });
  }
  for (let rep = 1; rep <= level.quick; rep++) steps.push({ kind: "quick", ms: QUICK_MS, rep, of: level.quick });
  return steps;
}

const roundMs = (level: Level) => plan(level).reduce((sum, s) => sum + s.ms, 0);

/** Today's rounds and the streak of days with at least one. Stored as "YYYYMMDD:rounds:streak". */
type Stats = { day: string; count: number; streak: number };

function loadStats(): Stats {
  const [day = "", count = "0", streak = "0"] = (localStorage.getItem("stats") ?? "").split(":");
  return { day, count: Number(count) || 0, streak: Number(streak) || 0 };
}

function yesterday(): string {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  return dayKey(d);
}

/** As shown: no rounds yet today if the last one was another day, and no streak if that day wasn't yesterday. */
function today(stats: Stats): Stats {
  const now = dayKey(new Date());
  if (stats.day === now) return stats;
  return { day: now, count: 0, streak: stats.day === yesterday() ? stats.streak : 0 };
}

const hhmm = (minute: number) => `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;

// ------------------------------------------------------------------------------------------------- the screens

type Mode = "idle" | "remind" | "round" | "paused" | "done";

type View = {
  mode: Mode;
  level: number;
  stats: Stats;
  settings: Settings;
  step: Step | null;
  /** ms left in the step, and in the whole round. */
  left: number;
  roundLeft: number;
  roundTotal: number;
  /** The section of the orb's animation, and a counter that changes when it must start again. */
  section: string;
  loop: boolean;
  take: number;
  nextRemind: number;
};

const X = 19;

function stepLook(step: Step): { word: string; color: string } {
  if (step.kind === "ready") return { word: "Ready", color: WHITE };
  if (step.kind === "hold") return { word: "HOLD", color: COLOR.hold };
  if (step.kind === "rest") return { word: "REST", color: COLOR.rest };
  return { word: "QUICK", color: COLOR.quick };
}

function front(v: View): Element[] {
  // A drawn animation keeps playing what it started with: a new section, or the same one again, gets a new id.
  const orb: Element = { id: `orb_${v.section}_${v.take % 2}`, type: "animation", path: "animations/lowkey.anim", section: v.section, loop: v.loop, x: 0, y: 0 };
  const today = `${v.stats.count}/${DAILY} TODAY`;
  if (v.mode === "idle") return [orb, text("word", `Level ${v.level + 1}`, "bold", COLOR.calm, X, -2), text("hint", today, "tiny", GRAY, X, 10)];
  if (v.mode === "remind") return [orb, text("word", "2 min?", "bold", WHITE, X, -2), text("hint", "START: GO", "tiny", GRAY, X, 10)];
  if (v.mode === "done") return [orb, text("word", "Done", "bold", COLOR.rest, X, -2), text("hint", today, "tiny", GRAY, X, 10)];
  if (v.mode === "paused") return [orb, text("word", "Paused", "bold", WHITE, X, -2), text("hint", "OK: GO ON", "tiny", GRAY, X, 10)];
  const step = v.step!;
  const look = stepLook(step);
  const secs = Math.max(1, Math.ceil(v.left / 1000));
  // No numbers: one bar per second (per lift, in the quick part), going dark one by one; dots below for the reps.
  const [bars, lit] =
    step.kind === "ready" ? [3, step.n] : step.kind === "quick" ? [step.of, step.of - step.rep + 1] : [Math.round(step.ms / 1000), secs];
  const out: Element[] = [orb, text("word", look.word, "bold", look.color, X, -2)];
  const pitch = bars > 10 ? 4 : 5;
  for (let i = 0; i < bars; i++) out.push(rect(`bar${i}`, X + i * pitch, 10, pitch - 1, 4, i < lit ? look.color : DARK));
  if (step.kind === "hold" || step.kind === "rest") {
    for (let i = 0; i < step.of; i++) out.push(rect(`rep${i}`, X + i * 3, 15, 2, 1, i < step.rep ? GRAY : DARK));
  }
  return out;
}

/** Back display, 160x80 in gray (the right 12 px are the firmware's status bar): the orb big, the round's progress. */
function back(v: View): Element[] {
  const on = { display: "back" };
  const R = 66;
  const level = LEVELS[v.level]!;
  const picture =
    v.mode === "done" ? "done" : v.mode === "round" && v.step ? (v.step.kind === "hold" || v.step.kind === "quick" ? "hold" : v.step.kind === "rest" ? "rest" : "idle") : "idle";
  const out: Element[] = [{ id: "b_orb", type: "image", path: `images/back_${picture}.png`, x: 33, y: 40, align: "center", display: "back" }];
  const line = (i: number, s: string, color = GRAY) => out.push(text(`b_line${i}`, s, "tiny", color, R, 22 + i * 9, on));

  if (v.mode === "round" || v.mode === "paused") {
    const step = v.step!;
    const look = v.mode === "paused" ? { word: "Paused", color: WHITE } : stepLook(step);
    out.push(text("b_title", look.word, "bold", WHITE, R, 4, on));
    if (step.kind === "ready") line(0, `Starting in ${step.n}`, WHITE);
    else if (step.kind === "quick") line(0, `Quick lift ${step.rep} of ${step.of}`, WHITE);
    else line(0, `${step.kind === "hold" ? "Lift and hold" : "Let go fully"}: ${Math.max(1, Math.ceil(v.left / 1000))} s`, WHITE);
    if (step.kind === "hold" || step.kind === "rest") line(1, `Rep ${step.rep} of ${step.of}`);
    line(2, v.mode === "paused" ? "OK: go on   BACK: stop" : "Breathe normally");
    // How far through the round.
    const W = 78;
    const done = Math.round(W * (1 - v.roundLeft / v.roundTotal));
    // Side by side, never stacked: the firmware doesn't promise which of two overlapping elements is on top.
    if (done > 0) out.push(rect("b_fill", R, 66, done, 3, WHITE, on));
    if (done < W) out.push(rect("b_bar", R + done, 66, W - done, 3, "#3A3A3AFF", on));
    out.push(text("b_left", `${Math.ceil(v.roundLeft / 1000)} s left`, "tiny", GRAY, R, 71, on));
    return out;
  }

  if (v.mode === "done") {
    out.push(text("b_title", "Nice one", "bold", WHITE, R, 4, on));
    line(0, `${v.stats.count} of ${DAILY} today`, WHITE);
    line(1, v.stats.streak > 1 ? `${v.stats.streak} days in a row` : "Keep it going");
    return out;
  }

  out.push(text("b_title", v.mode === "remind" ? "Time for one?" : "Lowkey", "bold", WHITE, R, 4, on));
  line(0, `Level ${v.level + 1}: ${level.reps} x ${level.hold} s`, WHITE);
  line(1, `+ ${level.quick} quick, ${Math.round(roundMs(level) / 60000)} min`);
  line(2, `${v.stats.count}/${DAILY} today${v.stats.streak > 1 ? `, ${v.stats.streak} day streak` : ""}`);
  line(3, v.nextRemind >= 0 ? `Next nudge ${hhmm(v.nextRemind)}` : "WHEEL level, START go");
  return out;
}

// ------------------------------------------------------------------------------------------------------- the app

function main(): void {
  const screen = createScreen(APP);
  let settings = readSettings(null);
  let stats = today(loadStats());
  let level = Math.min(LEVELS.length - 1, Math.max(0, Number(localStorage.getItem("level") ?? "0") || 0));
  let mode: Mode = "idle";
  let steps: Step[] = [];
  let index = 0;
  /** When the current step ends (ms), or, while paused, how much of it was left. */
  let stepEnd = 0;
  let pausedLeft = 0;
  let section = "idle";
  let loop = true;
  let take = 0;
  let ready = false;
  let stopped = false;
  /** The reminder slots (minute of day) already used today. */
  const reminded = new Set<number>();
  let remindDay = dayKey(new Date());
  let stepTimer: ReturnType<typeof setTimeout> | undefined;
  let secondTimer: ReturnType<typeof setInterval> | undefined;
  let motionTimer: ReturnType<typeof setTimeout> | undefined;
  let modeTimer: ReturnType<typeof setTimeout> | undefined;
  let minuteTimer: ReturnType<typeof setTimeout> | undefined;

  const report = (err: unknown) => console.error(`${APP}: ${errorText(err)}`);

  function play(path: string): void {
    if (settings.sound) void device.AudioPlay({ application_name: APP, path } as never).catch(report);
  }

  function nextRemind(): number {
    if (!settings.remind || stats.count >= DAILY) return -1;
    const now = new Date();
    const minute = now.getHours() * 60 + now.getMinutes();
    return settings.times.find((t) => t > minute && !reminded.has(t)) ?? -1;
  }

  function render(led?: string): void {
    if (stopped || !ready) return;
    const now = Date.now();
    const step = mode === "round" || mode === "paused" ? (steps[index] ?? null) : null;
    const left = mode === "paused" ? pausedLeft : Math.max(0, stepEnd - now);
    const after = steps.slice(index + 1).reduce((sum, s) => sum + s.ms, 0);
    const total = steps.reduce((sum, s) => sum + s.ms, 0) || 1;
    const view: View = {
      mode,
      level,
      stats: today(stats),
      settings,
      step,
      left,
      roundLeft: step ? left + after : 0,
      roundTotal: total,
      section,
      loop,
      take,
      nextRemind: nextRemind(),
    };
    void screen.show([...front(view), ...back(view)], led);
  }

  /** Plays a section of the orb from its first frame; `then` follows a one-shot when it ends. */
  function motion(name: string, isLoop: boolean, then?: { name: string; after: number }): void {
    if (motionTimer !== undefined) clearTimeout(motionTimer);
    motionTimer = undefined;
    section = name;
    loop = isLoop;
    take++;
    if (then) {
      motionTimer = setTimeout(() => {
        motionTimer = undefined;
        section = then.name;
        loop = true;
        take++;
        render();
      }, then.after);
    }
  }

  function clearRoundTimers(): void {
    if (stepTimer !== undefined) clearTimeout(stepTimer);
    if (secondTimer !== undefined) clearInterval(secondTimer);
    stepTimer = undefined;
    secondTimer = undefined;
  }

  function setMode(next: Mode, led?: string): void {
    if (modeTimer !== undefined) clearTimeout(modeTimer);
    modeTimer = undefined;
    mode = next;
    render(led);
  }

  function startRound(): void {
    clearRoundTimers();
    steps = plan(LEVELS[level]!);
    index = 0;
    mode = "round";
    console.log(`${APP}: round at level ${level + 1}`);
    beginStep(Date.now());
    // The seconds on the display; the steps themselves run on their own timer.
    secondTimer = setInterval(() => {
      if (mode === "round") {
        if (settings.tick && steps[index]?.kind !== "quick") play(SOUND.tick);
        render();
      }
    }, 1000);
  }

  /** Starts steps[index] at `at` (ms) and schedules the next one from that same clock, so the pacing doesn't drift. */
  function beginStep(at: number, remaining?: number): void {
    const step = steps[index]!;
    const fresh = remaining === undefined;
    stepEnd = at + (remaining ?? step.ms);
    if (fresh) {
      if (step.kind === "ready") {
        motion("ready", true);
        play(SOUND.tick);
      } else if (step.kind === "hold") {
        motion("rise", false, { name: "hold", after: TURN_MS });
        play(SOUND.lift);
      } else if (step.kind === "rest") {
        motion("fall", false, { name: "rest", after: TURN_MS });
        play(SOUND.release);
      } else {
        motion("flick", false);
        play(SOUND.lift);
      }
    }
    render();
    stepTimer = setTimeout(() => {
      stepTimer = undefined;
      index++;
      if (index >= steps.length) finishRound();
      else beginStep(stepEnd);
    }, Math.max(0, stepEnd - Date.now()));
  }

  function finishRound(): void {
    clearRoundTimers();
    const shown = today(stats);
    stats = { day: shown.day, count: shown.count + 1, streak: shown.count > 0 ? shown.streak : shown.streak + 1 };
    localStorage.setItem("stats", `${stats.day}:${stats.count}:${stats.streak}`);
    console.log(`${APP}: round done, ${stats.count} today, streak ${stats.streak}`);
    play(SOUND.done);
    motion("done", false, { name: "idle", after: DONE_MS });
    setMode("done", COLOR.rest);
    modeTimer = setTimeout(() => {
      modeTimer = undefined;
      if (mode === "done") setMode("idle");
    }, 8000);
  }

  function stopRound(): void {
    clearRoundTimers();
    motion("idle", true);
    setMode("idle");
  }

  function pause(): void {
    if (mode !== "round") return;
    pausedLeft = Math.max(0, stepEnd - Date.now());
    clearRoundTimers();
    mode = "paused";
    render();
  }

  function resume(): void {
    if (mode !== "paused") return;
    mode = "round";
    beginStep(Date.now(), pausedLeft);
    secondTimer = setInterval(() => {
      if (mode === "round") {
        if (settings.tick && steps[index]?.kind !== "quick") play(SOUND.tick);
        render();
      }
    }, 1000);
  }

  function checkReminder(): void {
    const now = new Date();
    const day = dayKey(now);
    if (day !== remindDay) {
      remindDay = day;
      reminded.clear();
    }
    if (!settings.remind || mode !== "idle" || today(stats).count >= DAILY) return;
    const minute = now.getHours() * 60 + now.getMinutes();
    // A slot reminds once, within half an hour of its time.
    const slot = settings.times.find((t) => minute >= t && minute - t < 30 && !reminded.has(t));
    if (slot === undefined) return;
    reminded.add(slot);
    console.log(`${APP}: reminder ${hhmm(slot)}`);
    motion("remind", true);
    setMode("remind", WHITE);
    play(SOUND.nudge);
    modeTimer = setTimeout(() => {
      modeTimer = undefined;
      if (mode === "remind") {
        motion("idle", true);
        setMode("idle");
      }
    }, REMIND_MS);
  }

  /** Wakes once a minute, on the minute: the reminders, and a new day at midnight. */
  function scheduleMinute(): void {
    minuteTimer = setTimeout(() => {
      minuteTimer = undefined;
      if (stopped) return;
      checkReminder();
      if (mode === "idle") render();
      scheduleMinute();
    }, 60000 - (Date.now() % 60000) + 50);
  }

  function quit(): void {
    stopped = true;
    clearRoundTimers();
    for (const t of [motionTimer, modeTimer, minuteTimer]) if (t !== undefined) clearTimeout(t);
    // The handler calling quit() is the last handle: detach it once that callback has returned.
    setTimeout(unbind, 0);
  }

  const unbind = listen("input", (event) => {
    if (stopped || !ready) return;
    if (event.key === "encoder") {
      if (mode === "idle") {
        const next = Math.min(LEVELS.length - 1, Math.max(0, level + event.delta));
        if (next !== level) {
          level = next;
          localStorage.setItem("level", String(level));
          render();
        }
      }
      return;
    }
    if (event.action !== "short") return;
    if (event.key === "start") {
      if (mode === "idle" || mode === "remind" || mode === "done") startRound();
      else if (mode === "round") pause();
      else if (mode === "paused") resume();
    } else if (event.key === "ok") {
      if (mode === "round") pause();
      else if (mode === "paused") resume();
      else startRound();
    } else if (event.key === "back") {
      // Firmware 1.3.1 clears the app's screen on a short Back.
      screen.reset();
      if (mode === "round" || mode === "paused" || mode === "remind" || mode === "done") stopRound();
      else quit();
    }
  });

  void loadValues()
    .then((values) => {
      settings = readSettings(values);
    })
    .catch(report)
    .finally(() => {
      if (stopped) return;
      ready = true;
      motion("idle", true);
      render();
      checkReminder();
      scheduleMinute();
    });
}

main();
