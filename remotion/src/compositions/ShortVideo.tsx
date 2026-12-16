import React from "react";
import { AbsoluteFill, useVideoConfig } from "remotion";
import { Video, Audio } from "@remotion/media";
import type { ShortVideoProps } from "../lib/types";
import { Subtitles } from "./Subtitles";
import { HookOverlay } from "./HookOverlay";
import { VideoEffects } from "./VideoEffects";
import { ReframedVideo } from "./ReframedVideo";
import { BrollLayer } from "./BrollLayer";
import { OverlaysLayer } from "./OverlaysLayer";
import { AudioLayer } from "./AudioLayer";
import { TextOverlays } from "./TextOverlays";
import { TransitionOverlay } from "./TransitionOverlay";
import { TransitionZoom } from "./TransitionZoom";
import { remapCaptions } from "../lib/edl";
import { ProductionAudio } from './ProductionAudio';
import { LogoWatermark } from './LogoWatermark';
import { Sequence } from 'remotion';

/**
 * Main composition that layers all post-processing on top of the base video.
 * Uses @remotion/media Video for browser-side rendering compatibility.
 *
 * Base layer is either the pre-baked clip (videoUrl) or, when framing +
 * sourceVideoUrl are provided, a live non-destructive reframe of the original
 * 16:9 source (see ReframedVideo).
 */
export const ShortVideo: React.FC<Record<string, unknown>> = (rawProps) => {
  const { videoUrl, sourceVideoUrl, framing, subtitles, hook, effects, branding, logo, productionMusic, commentary } =
    rawProps as unknown as ShortVideoProps;
  const { fps } = useVideoConfig();

  // Caption words are stored in ms relative to captionsOriginFrame. Remap them
  // onto the output timeline (handles trims/cuts/reorder/duplication), dropping
  // words whose content was removed. Memoized so the O(clips×words) walk doesn't
  // re-run every playback frame.
  const remapped = React.useMemo(
    () => (subtitles && framing ? remapCaptions(subtitles.captions, framing, fps) : null),
    [subtitles, framing, fps]
  );
  const effectiveSubtitles =
    subtitles && remapped ? { ...subtitles, captions: remapped } : subtitles;

  return (
    <AbsoluteFill style={{ backgroundColor: "#000" }}>
      {/* Layers 1+2: footage (base video + b-roll). When framing exists they
          are wrapped in TransitionZoom so the zoom cut-style scales the
          FOOTAGE only — captions/text/overlays (layers 3+) are not scaled. */}
      {framing ? (
        <TransitionZoom framing={framing}>
          {/* Layer 1: Base video with optional zoom/color effects */}
          <VideoEffects config={effects}>
            {sourceVideoUrl ? (
              <ReframedVideo src={sourceVideoUrl} framing={framing} />
            ) : (
              <Video
                src={videoUrl}
                style={{ width: "100%", height: "100%", objectFit: "cover" }}
              />
            )}
          </VideoEffects>

          {/* Layer 2: B-roll inserts (cover the base during a span). Renders
              legacy `broll[]` only — normalizeFraming migrates it into
              `overlays[]` on load, so in practice this is empty once a
              framing has passed through the editor. */}
          <BrollLayer framing={framing} />

          {/* Layer 2b: generic overlay track (video/image), supersedes b-roll */}
          <OverlaysLayer framing={framing} />
        </TransitionZoom>
      ) : (
        // No framing: plain base video, no zoom transition / b-roll.
        <VideoEffects config={effects}>
          <Video
            src={videoUrl}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        </VideoEffects>
      )}

      {/* Layer 3: Transitions (fade in/out, smooth cuts) — darkens picture */}
      {framing && <TransitionOverlay framing={framing} />}

      {/* Layer 4: Animated subtitles */}
      {effectiveSubtitles && <Subtitles config={effectiveSubtitles} />}

      {/* Layer 5: Free-positioned text overlays */}
      {framing && <TextOverlays framing={framing} />}

      {/* Layer 6: Hook text overlay */}
      {hook && <HookOverlay config={hook} />}
      {/* Source logo watermark replaces the plain-text brand label when present */}
      {logo ? <LogoWatermark config={logo} /> : branding && <div style={{position: 'absolute', left: '10%', bottom: '12%', color: 'white',
        fontFamily: 'sans-serif', fontSize: 22, opacity: 0.85, textShadow: '0 2px 4px #000'}}>{branding}</div>}
      {productionMusic && <ProductionAudio config={productionMusic} />}
      {commentary && <Sequence from={Math.round(commentary.fromSec * fps)}
        durationInFrames={Math.max(1, Math.round((commentary.untilSec-commentary.fromSec) * fps))}>
        <div style={{position:'absolute',left:'10%',right:'16%',top:'18%',color:'white',fontFamily:'sans-serif',
          fontSize:28,lineHeight:1.35,padding:18,background:'rgba(0,0,0,0.8)',borderRadius:10}}>
          <div style={{fontSize:18,marginBottom:8,color:'#FFDD00'}}>{commentary.label}</div>{commentary.text}
        </div>
      </Sequence>}

      {/* Layer 7: Background music (legacy single-track field). normalizeFraming
          migrates this into `audio[]` on load, so in practice this is null
          once a framing has passed through the editor. */}
      {framing?.music && (
        <Audio src={framing.music.url} volume={framing.music.volume} loop />
      )}

      {/* Layer 7b: generic audio track (SFX + music), supersedes `music` */}
      {framing && <AudioLayer framing={framing} />}
    </AbsoluteFill>
  );
};
