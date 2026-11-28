import { duckedVolume } from './audioDucking';
const speech = [{ startMs: 1000, endMs: 2000 }];
if (duckedVolume(0, speech) !== 0.16) throw new Error('Music should remain audible outside speech');
if (Math.abs(duckedVolume(1500, speech) - 0.035) > 0.00001) throw new Error('Music must duck under speech');
if (duckedVolume(2200, speech) <= 0.035 || duckedVolume(2200, speech) >= 0.16) throw new Error('Release must be gradual');
console.log('audio ducking self-check passed');
