import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";

import type { Car } from "@/lib/blitzer-api";
import { blitzesCrossed, formatKmh, isOverAt } from "@/lib/speed";
import { cn } from "@/lib/utils";

type Shot = { key: number; car: Car };

type FrameVideo = HTMLVideoElement & {
  requestVideoFrameCallback?: (callback: () => void) => number;
  cancelVideoFrameCallback?: (handle: number) => void;
};

/**
 * Result video with the speed camera effects: a red frame while any car is
 * above the limit, and a flash plus "screenshot" of the Blitzerfoto when the
 * video passes the moment the photo was taken.
 */
export const BlitzVideo = forwardRef<HTMLVideoElement, { src: string; cars: Car[] }>(
  function BlitzVideo({ src, cars }, forwarded) {
    const video = useRef<HTMLVideoElement>(null);
    useImperativeHandle(forwarded, () => video.current as HTMLVideoElement);
    const [over, setOver] = useState(false);
    const [shots, setShots] = useState<Shot[]>([]);
    const last = useRef<number | null>(null);
    const counter = useRef(0);

    const check = useCallback(
      (playing: boolean) => {
        const player = video.current;
        if (!player) return;
        const t = player.currentTime;
        setOver(isOverAt(cars, t));
        const previous = last.current;
        last.current = t;
        if (!playing || previous === null) return;
        const crossed = blitzesCrossed(cars, previous, t).filter((car) => car.snapshotUrl);
        if (crossed.length === 0) return;
        setShots((current) => [
          ...current,
          ...crossed.map((car) => ({ key: ++counter.current, car })),
        ]);
      },
      [cars],
    );

    useEffect(() => {
      const player = video.current as FrameVideo | null;
      if (!player) return;
      let handle: number | null = null;
      let usesFrames = false;

      const loop = () => {
        check(!player.paused);
        if (player.paused || player.ended) {
          handle = null;
          return;
        }
        if (player.requestVideoFrameCallback) {
          usesFrames = true;
          handle = player.requestVideoFrameCallback(loop);
        } else {
          handle = requestAnimationFrame(loop);
        }
      };
      const stop = () => {
        if (handle === null) return;
        if (usesFrames) player.cancelVideoFrameCallback?.(handle);
        else cancelAnimationFrame(handle);
        handle = null;
      };
      const onPlay = () => {
        stop();
        last.current = player.currentTime;
        loop();
      };
      const onSeek = () => {
        // a jump never fires the flash
        last.current = null;
        check(false);
      };
      const onPause = () => check(false);
      const onTime = () => {
        if (player.paused) check(false);
      };

      player.addEventListener("play", onPlay);
      player.addEventListener("seeked", onSeek);
      player.addEventListener("pause", onPause);
      player.addEventListener("timeupdate", onTime);
      check(false);
      return () => {
        stop();
        player.removeEventListener("play", onPlay);
        player.removeEventListener("seeked", onSeek);
        player.removeEventListener("pause", onPause);
        player.removeEventListener("timeupdate", onTime);
      };
    }, [check]);

    const done = (key: number) => setShots((current) => current.filter((shot) => shot.key !== key));

    return (
      <div
        className={cn(
          "animate-rise relative overflow-hidden rounded-3xl border border-border bg-card transition-[box-shadow,border-color] duration-200",
          over && "animate-over-glow border-red-600",
        )}
        data-over={over}
      >
        <video
          ref={video}
          src={src}
          controls
          playsInline
          preload="metadata"
          aria-label="Ergebnisvideo"
          className="aspect-video w-full bg-background"
        />
        {over ? (
          <span className="pointer-events-none absolute left-3 top-3 rounded-full bg-red-600 px-3 py-1 text-xs font-bold uppercase tracking-widest text-white shadow-lg">
            Zu schnell
          </span>
        ) : null}
        <div
          className="pointer-events-none absolute inset-0 [container-type:size]"
          aria-live="polite"
        >
          {shots.map((shot) => (
            <div key={shot.key}>
              <div className="animate-blitz-flash absolute inset-0 bg-white" />
              <a
                href={shot.car.snapshotUrl ?? undefined}
                target="_blank"
                rel="noreferrer"
                onAnimationEnd={(event) => {
                  if (event.target === event.currentTarget) done(shot.key);
                }}
                className="animate-blitz-shot pointer-events-auto absolute bottom-4 right-4 w-[30%] min-w-28 max-w-72 overflow-hidden rounded-xl border-2 border-white bg-black shadow-2xl"
              >
                <img
                  src={shot.car.snapshotUrl ?? undefined}
                  alt={`Blitzerfoto von Auto #${shot.car.id}`}
                  className="block w-full"
                />
                <span className="block bg-red-600 px-2 py-1 text-center text-xs font-bold tabular-nums text-white">
                  Geblitzt · {formatKmh(shot.car.kmh)} km/h
                </span>
              </a>
            </div>
          ))}
        </div>
      </div>
    );
  },
);
