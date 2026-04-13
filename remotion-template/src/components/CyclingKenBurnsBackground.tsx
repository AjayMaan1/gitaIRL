import React from "react";
import {
  AbsoluteFill,
  Sequence,
  interpolate,
  useCurrentFrame,
} from "remotion";
import { KenBurnsImage } from "./KenBurnsImage";
import { VIDEO_CONFIG, KenBurnsDirection } from "../config";

interface CyclingKenBurnsBackgroundProps {
  images: string[];
  durationInFrames: number;
  overlay?: string;
  crossfadeDuration?: number;
  alt?: string;
}

const CLAMP = {
  extrapolateLeft: "clamp" as const,
  extrapolateRight: "clamp" as const,
};

/**
 * Cycles through multiple Ken Burns images with crossfade transitions.
 * Duration is split evenly among images, with adjacent images overlapping
 * by `crossfadeDuration` frames for smooth blending.
 */
export const CyclingKenBurnsBackground: React.FC<
  CyclingKenBurnsBackgroundProps
> = ({
  images,
  durationInFrames,
  overlay,
  crossfadeDuration: rawCrossfade = 15,
  alt = "Bhagavad Gita verse illustration",
}) => {
  const count = images.length;
  const stride = Math.floor(durationInFrames / count);
  const crossfade = Math.min(rawCrossfade, Math.floor(stride / 3));

  const directions = VIDEO_CONFIG.KEN_BURNS.directions;
  const englishMotion = VIDEO_CONFIG.KEN_BURNS.slideMotion.english;
  const zoom = englishMotion?.zoom ?? VIDEO_CONFIG.KEN_BURNS.zoomAmount;
  const pan = englishMotion?.pan ?? VIDEO_CONFIG.KEN_BURNS.panAmount;

  return (
    <AbsoluteFill>
      {images.map((src, i) => {
        const isFirst = i === 0;
        const isLast = i === count - 1;
        const from = i * stride;
        const dur = isLast ? durationInFrames - from : stride + crossfade;
        const direction = directions[i % directions.length] as KenBurnsDirection;

        return (
          <Sequence key={i} from={from} durationInFrames={dur}>
            <FadeSegment
              isFirst={isFirst}
              isLast={isLast}
              crossfadeFrames={crossfade}
              durationInFrames={dur}
            >
              <KenBurnsImage
                src={src}
                durationInFrames={dur}
                direction={direction}
                zoomAmount={zoom}
                panAmount={pan}
                overlay={overlay}
                alt={`${alt} (${i + 1}/${count})`}
              />
            </FadeSegment>
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};

const FadeSegment: React.FC<{
  isFirst: boolean;
  isLast: boolean;
  crossfadeFrames: number;
  durationInFrames: number;
  children: React.ReactNode;
}> = ({ isFirst, isLast, crossfadeFrames, durationInFrames, children }) => {
  const frame = useCurrentFrame();

  const fadeIn = isFirst
    ? 1
    : interpolate(frame, [0, crossfadeFrames], [0, 1], CLAMP);

  const fadeOut = isLast
    ? 1
    : interpolate(
        frame,
        [durationInFrames - crossfadeFrames, durationInFrames],
        [1, 0],
        CLAMP,
      );

  return (
    <AbsoluteFill style={{ opacity: fadeIn * fadeOut }}>{children}</AbsoluteFill>
  );
};
