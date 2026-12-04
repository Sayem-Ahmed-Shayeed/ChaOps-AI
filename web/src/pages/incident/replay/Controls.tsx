// The replay's controls: play, pause, step back and forward, back to the start, and the speed.



const SPEEDS = [1, 2, 4];

// Drawn icons: the Unicode play and back symbols render as colour emoji on some systems.
const ICON_PATHS = {
  play: "M4 2.5v11l9-5.5z",
  pause: "M3.5 2.5h3v11h-3zM9.5 2.5h3v11h-3z",
  back: "M10.5 3 5.5 8l5 5",
  next: "M5.5 3l5 5-5 5",
  start: "M3.5 3v10M12 3 6.5 8l5.5 5z",
};

function Icon({ name }: { name: keyof typeof ICON_PATHS }) {
  const stroked = name === "back" || name === "next";
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" className="size-3.5 shrink-0">
      <path
        d={ICON_PATHS[name]}
        fill={stroked ? "none" : "currentColor"}
        stroke="currentColor"
        strokeWidth={stroked ? 2 : 1.2}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function Controls({
  cursor,
  last,
  running,
  speed,
  onPlay,
  onPause,
  onJump,
  onSpeed,
  onShowAll,
}: {
  cursor: number | null;
  last: number;
  running: boolean;
  speed: number;
  onPlay: () => void;
  onPause: () => void;
  onJump: (to: number) => void;
  onSpeed: (s: number) => void;
  onShowAll: () => void;
}) {
  const btn =
    "inline-flex items-center gap-1.5 rounded-md border border-stone-300 bg-white px-2.5 py-1 text-sm text-stone-700 hover:bg-stone-50 disabled:cursor-not-allowed disabled:opacity-40";

  if (cursor === null) {
    return (
      <button
        type="button"
        onClick={onPlay}
        className="inline-flex items-center gap-1.5 rounded-md bg-leaf-800 px-3 py-1.5 text-sm font-medium text-white hover:bg-leaf-700"
      >
        <Icon name="play" />
        Replay from step 1
      </button>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className={btn} onClick={() => onJump(0)} disabled={cursor === 0} title="Back to step 1" aria-label="Back to step 1">
        <Icon name="start" />
      </button>
      <button type="button" className={btn} onClick={() => onJump(cursor - 1)} disabled={cursor === 0}>
        <Icon name="back" />
        Back
      </button>
      {running ? (
        <button
          type="button"
          onClick={onPause}
          className="inline-flex items-center gap-1.5 rounded-md bg-chai-600 px-3 py-1 text-sm font-medium text-white hover:bg-chai-500"
        >
          <Icon name="pause" />
          Pause
        </button>
      ) : (
        <button
          type="button"
          onClick={onPlay}
          className="inline-flex items-center gap-1.5 rounded-md bg-leaf-800 px-3 py-1 text-sm font-medium text-white hover:bg-leaf-700"
        >
          <Icon name="play" />
          {cursor >= last ? "Replay again" : "Play"}
        </button>
      )}
      <button type="button" className={btn} onClick={() => onJump(cursor + 1)} disabled={cursor >= last}>
        Next
        <Icon name="next" />
      </button>
      <div className="flex overflow-hidden rounded-md border border-stone-300" role="group" aria-label="Replay speed">
        {SPEEDS.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => onSpeed(s)}
            className={`px-2 py-1 text-xs tabular ${s === speed ? "bg-leaf-800 text-white" : "bg-white text-stone-700 hover:bg-stone-50"}`}
          >
            {s}×
          </button>
        ))}
      </div>
      <button type="button" className={btn} onClick={onShowAll}>
        Show all
      </button>
    </div>
  );
}
