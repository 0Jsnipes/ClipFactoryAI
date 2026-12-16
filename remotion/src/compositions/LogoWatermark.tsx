import React from "react";
import { Img } from "remotion";
import type { LogoConfig, LogoPosition } from "../lib/types";

/**
 * Safe zone, as a fraction of the frame. Every position keeps the logo this far
 * from the edges so it never touches the screen edge or sits under the
 * TikTok/YouTube Shorts top bar. The bottom row stops above the caption band
 * (captions are centred around 70% down the frame) and the platform buttons.
 */
const SIDE_MARGIN = 0.08;
const TOP_MARGIN = 0.1;
const BOTTOM_ROW_END = 0.34; // logo's bottom edge sits 34% up from the bottom

/** CSS placement for a logo position. Pure, so it is easy to reason about. */
export function logoPlacement(position: LogoPosition): React.CSSProperties {
  const [row, col] =
    position === "center" ? ["middle", "center"] : (position.split("-") as [string, string]);
  const style: React.CSSProperties = { position: "absolute" };
  const shift: string[] = [];

  if (col === "left") style.left = `${SIDE_MARGIN * 100}%`;
  else if (col === "right") style.right = `${SIDE_MARGIN * 100}%`;
  else {
    style.left = "50%";
    shift.push("translateX(-50%)");
  }

  if (row === "top") style.top = `${TOP_MARGIN * 100}%`;
  else if (row === "bottom") style.bottom = `${BOTTOM_ROW_END * 100}%`;
  else {
    style.top = "50%";
    shift.push("translateY(-50%)");
  }

  if (shift.length) style.transform = shift.join(" ");
  return style;
}

export const LogoWatermark: React.FC<{ config: LogoConfig }> = ({ config }) => {
  // Width is a fraction of the frame; height follows the image's own shape but
  // is capped so a tall logo can't cover the speaker.
  return (
    <div style={{ ...logoPlacement(config.position), width: `${config.size * 100}%`, pointerEvents: "none" }}>
      <Img
        src={config.url}
        style={{
          display: "block",
          width: "100%",
          height: "auto",
          maxHeight: 1920 * 0.2,
          objectFit: "contain",
          opacity: config.opacity,
        }}
      />
    </div>
  );
};
