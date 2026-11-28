import React from 'react';
import { Audio } from '@remotion/media';
import { useVideoConfig } from 'remotion';
import { duckedVolume, type SpeechSpan } from '../lib/audioDucking';

export interface ProductionMusic { url: string; volume: number; duckedVolume: number; speech: SpeechSpan[] }

export const ProductionAudio: React.FC<{ config: ProductionMusic }> = ({ config }) => {
  const { fps } = useVideoConfig();
  return <Audio src={config.url} loop loopVolumeCurveBehavior="extend"
    volume={(frame) => duckedVolume(frame / fps * 1000, config.speech, config.volume, config.duckedVolume)} />;
};
